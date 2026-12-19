"""Named, immutable Atlas snapshots with explicit common-base merges."""

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import atlas_stream
from atlas import pack, readfile, require, sha


def directory(root, key):
    import world

    path = root / world.ident(key)
    require(
        path.is_dir() and path.resolve() == root.resolve() / key,
        "invalid version directory",
    )
    return path


def checked(folder):
    for p in folder.rglob("*"):
        require(
            not p.is_symlink()
            and p.resolve() == folder.resolve() / p.relative_to(folder)
            and (p.is_dir() or p.stat().st_nlink == 1),
            "invalid snapshot entry",
        )


def load(folder):
    scene = readfile(folder / "scene.json")
    catalog = readfile(folder / "atlas.json")
    state = sha(scene + catalog)
    file = folder / "revision.json"
    if file.exists():
        record = json.loads(readfile(file))
        require(record["state"] == state, "modified version " + folder.name)
    else:
        record = dict(state=state, parents=[], action="base")
    return json.loads(scene), record


def history(root, source):
    pending = [source]
    seen = {}
    while pending:
        name = pending.pop()
        if name in seen:
            continue
        require(len(seen) < 256, "history limit exceeded")
        _, record = load(directory(root, name))
        seen[name] = record
        pending.extend(record["parents"])
    for record in seen.values():
        for key, digest in record["parents"].items() if record["parents"] else ():
            require(seen[key]["state"] == digest, "version lineage mismatch")
    return seen


def changes(a, b):
    return {
        k: sorted(
            n
            for n in a.get(k, {}).keys() | b.get(k, {}).keys()
            if a.get(k, {}).get(n) != b.get(k, {}).get(n)
        )
        for k in ("nodes", "assets", "tags", "libraries")
    }


def merge(base, left, right):
    result = {}
    conflicts = []
    missing = object()

    def resolve(path, a, b, c):
        if b == c or c == a:
            return b
        if b == a:
            return c
        conflicts.append(path)
        return missing

    for field in sorted(base.keys() | left.keys() | right.keys()):
        values = [d.get(field, missing) for d in (base, left, right)]
        if field in ("nodes", "assets", "tags", "libraries"):
            tables = [{} if v is missing else v for v in values]
            result[field] = {}
            for key in sorted(set().union(*tables)):
                value = resolve(
                    field + "." + key, *(t.get(key, missing) for t in tables)
                )
                if value is not missing:
                    result[field][key] = value
        else:
            value = resolve(field, *values)
            if value is not missing:
                result[field] = value
    return result, conflicts


def inspect(root, source, q):
    path = directory(root, source)
    action = q.get("action", "load")
    if action == "load":
        return atlas_stream.Stream(
            path, q.get("capacity", 4), q.get("budget", 67108864)
        ).follow(q["steps"])
    if action == "seams":
        return atlas_stream.audit(
            path, directory(root, q["against"]) if "against" in q else None
        )
    if action == "history":
        return dict(versions=history(root, source))
    if action == "diff":
        other = directory(root, q["against"])
        return dict(changed=changes(load(other)[0], load(path)[0]))
    raise ValueError("unknown stream operation")


def publish(
    root, cli, source, output, request, notify=lambda *a: None, *, stage_root=None
):
    import world

    root = Path(root)
    dest = (stage_root or root) / world.ident(output)
    require(not os.path.lexists(dest), "version already exists")
    base = directory(root, source)
    checked(base)
    original, record = load(base)
    parents = {source: record["state"]}
    doc = original
    action = request["action"]
    prior = [base]
    patch = {}
    if action == "edit":
        patch = request["patch"]
        require(isinstance(patch, dict), "expected atlas patch")
    elif action == "merge":
        branches = []
        parents = {}
        for key in ("left", "right"):
            name = request[key]
            branch = directory(root, name)
            checked(branch)
            require(source in history(root, name), "not a common base")
            scene, info = load(branch)
            branches.append(scene)
            parents[name] = info["state"]
            prior.append(branch)
        doc, conflicts = merge(original, *branches)
        if conflicts:
            return dict(published=False, conflicts=conflicts)
    elif action == "restore":
        name = request["version"]
        require(name in history(root, source), "restore an ancestor")
        ancestor = directory(root, name)
        checked(ancestor)
        doc, _ = load(ancestor)
        prior.append(ancestor)
    else:
        raise ValueError("unknown revision action")
    # Publish only after full geometric validation and comparison of all boundary contacts.
    with TemporaryDirectory(dir=root) as tmp:
        stage = Path(tmp) / "snapshot"
        try:
            report = world.assemble(
                cli, root, doc, stage, prior, partition=patch, notify=notify
            )
        except ValueError as exc:
            if action != "merge":
                raise
            try:
                reason = json.loads(str(exc))["examples"]
            except (ValueError, KeyError, TypeError):
                reason = str(exc)[:512]
            return dict(published=False, conflicts=[dict(geometry=reason)])
        previous = prior[-1] if action == "restore" else base
        audit = atlas_stream.audit(stage, previous)
        if audit["lost"]:
            return dict(published=False, conflicts=[dict(seams=audit["examples"])])
        result, info = load(stage)
        delta = changes(original, result)
        info.update(
            action=action,
            parents=parents,
            author=request.get("author", "agent"),
            changes={k: len(v) for k, v in delta.items()},
        )
        (stage / "revision.json").write_bytes(pack(info))
        (stage / "seams.json").write_bytes(pack(audit))
        require(not os.path.lexists(dest), "version already exists")
        stage.rename(dest)
    return dict(
        published=True, output=output, revision=info, atlas=report["atlas"], seams=audit
    )
