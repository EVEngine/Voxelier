"""Local, versioned project batches. Uses only Python's standard library."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile

NAME = r"[a-z][a-z0-9_-]{0,39}"
FILE = r"[A-Za-z0-9_-]{1,96}\.(?:json|vox|png|jpg|jpeg|glb|obj)"
ACTIONS = ("list", "status", "undo", "redo")
PROJECT = "voxelier_session"
BATCH = "voxelier_batch"
SEARCH = "voxelier_search"
NAME_SCHEMA = {"type": "string", "pattern": "^"+NAME+"$"}


def schema(fields, *required):
    return dict(type="object", properties=fields, required=list(required), additionalProperties=False)


VERSION = dict(type="integer", minimum=0)
SPECS = {
    PROJECT: ("List projects with action list. For status, undo or redo supply project. Undo/redo preserve every file.",
              schema(dict(project=NAME_SCHEMA, action=dict(type="string", enum=list(ACTIONS)),
                          revision=VERSION), "action")),
    SEARCH: ("Find assets by filename, alias, or tag. Omit project for all workspace files.",
             schema(dict(project=NAME_SCHEMA, query=dict(type="string", maxLength=96),
                         offset=VERSION, limit=dict(type="integer", minimum=1, maximum=100)))),
    BATCH: ("Run 1-24 native asset tools or enabled vision edits as one project revision. Use @alias for input, a fresh output filename "
            "and optional as to bind that output. No nested batches or external mesh sidecars.",
            schema(dict(project=NAME_SCHEMA, revision=VERSION, steps=dict(type="array", minItems=1, maxItems=24,
                items=schema({"tool": dict(type="string"), "arguments": dict(type="object"),
                              "as": NAME_SCHEMA, "tags": dict(type="array", maxItems=12,
                              items=dict(type="string", minLength=1, maxLength=40))}, "tool", "arguments"))),
                   "project", "steps"))
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def normal(path):
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "Use a regular file without links")
    return info


def valid(name):
    return (isinstance(name, str) and re.fullmatch(FILE, name)
            and not re.fullmatch("CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9]", name.split(".")[0], re.I))


def digest(file):
    with file.open("rb") as f:
        h = hashlib.sha256()
        for chunk in iter(lambda: f.read(1024*1024), b""):
            h.update(chunk)
        return h.hexdigest()


def load(path):
    if not os.path.lexists(path):
        return dict(revision=0, cursor=0, history=[])
    require(normal(path).st_size <= 4*1024*1024, "Project metadata too large")
    state = json.loads(path.read_bytes())
    require(0 <= state["cursor"] <= len(state["history"]), "Invalid project history")
    for change in state["history"]:
        for record in change:
            require(valid(record["file"]) and re.fullmatch(NAME, record["alias"]), "Invalid asset record")
    return state


def active(state):
    return {item["alias"]:item for step in state["history"][:state["cursor"]] for item in step}


def summary(state, project):
    return dict(project=project, revision=state["revision"], undo=state["cursor"],
                redo=len(state["history"])-state["cursor"],
                aliases={k:v["file"] for k,v in active(state).items()})


def search(root, state, args):
    query = args.get("query","")
    offset, limit = args.get("offset",0), args.get("limit",40)
    require(isinstance(query,str) and len(query)<=96 and type(offset) is int and offset>=0 and
            type(limit) is int and 1<=limit<=100, "Invalid search options")
    rows = []
    if "project" in args:
        records = active(state).values()
    else:
        records = (dict(file=p.name, alias="", tags=[]) for p in root.iterdir() if valid(p.name))
    for rec in records:
        if query.casefold() not in " ".join([rec["file"],rec["alias"],*rec["tags"]]).casefold():
            continue
        item = dict(rec)
        try:
            info = normal(root/rec["file"])
            item["bytes"] = info.st_size
        except (OSError,ValueError):
            if "project" not in args:
                continue
            item["unavailable"] = True
        rows.append(item)
    rows.sort(key=lambda x:(x["file"],x["alias"]))
    return dict(total=len(rows), results=rows[offset:offset+limit], revision=state["revision"])


def execute(root, cli, name, args, notify=lambda *a:None, vision=None):
    require(name in SPECS and isinstance(args,dict), "Unknown workspace command")
    spec = SPECS[name][1]
    require(set(spec["required"])<=args.keys()<=spec["properties"].keys(), "Check required fields")
    if name==PROJECT and args["action"]=="list":
        projects = []
        for path in root.glob(".voxelier-*.json"):
            key = path.name[10:-5]
            if re.fullmatch(NAME,key) and path.is_file() and not path.is_symlink():
                projects.append(key)
        return dict(projects=sorted(projects)[:512],total=len(projects))
    require(name==SEARCH or "project" in args,"Supply a project name")
    project = args.get("project","default")
    require(isinstance(project,str) and re.fullmatch(NAME, project), "Invalid project name")
    meta = root/(".voxelier-"+project+".json")
    if name == SEARCH:
        return search(root, load(meta) if "project" in args else {"revision":0}, args)
    action = args.get("action","batch")
    require(name == BATCH or action in ACTIONS, "Unknown project action")
    if action == "status":
        return summary(load(meta), project)
    lock = root/(".voxelier-"+project+".lock")
    try:
        lock.mkdir()
    except FileExistsError:
        raise ValueError("Project busy. Retry after the current writer exits.")
    try:
        state = load(meta)
        version = args.get("revision",state["revision"])
        require(type(version) is int and version == state["revision"], "Stale revision. Read project status.")
        with tempfile.TemporaryDirectory(dir=root, prefix=".voxelier-stage-") as tmp:
            stage = Path(tmp)
            records, results = [], []
            if name == BATCH:
                records, results = run_steps(root, stage, cli, active(state), args["steps"], notify, vision)
                state["history"] = state["history"][:state["cursor"]] + [records]
                state["cursor"] += 1
            else:
                state["cursor"] += -1 if action=="undo" else 1
                require(0<=state["cursor"]<=len(state["history"]), "No revision to "+action)
                for rec in active(state).values():
                    path = root/rec["file"]
                    normal(path)
                    require(digest(path)==rec["sha256"], "Cannot restore changed file "+rec["file"])
            state["revision"] += 1
            response = summary(state,project)
            require(len(response["aliases"]) <= 512, "Use another project after 512 aliases")
            blob = json.dumps(state).encode()
            require(len(blob)<=4*1024*1024,"Use a new project for further revisions")
            journal = stage/".state"
            journal.write_bytes(blob)
            created = []
            try:
                for rec in records:
                    path = root/rec["file"]
                    with path.open("xb") as dst:
                        created.append(path)
                        with (stage/path.name).open("rb") as src:
                            shutil.copyfileobj(src,dst)
                os.replace(journal,meta)
            except BaseException:
                for path in created:
                    path.unlink(missing_ok=True)
                raise
            response["steps"] = results
            return response
    finally:
        lock.rmdir()


def run_steps(root, stage, cli, aliases, steps, notify, vision):
    require(isinstance(steps,list) and 1<=len(steps)<=24, "Expected 1..24 steps")
    tools = {t["name"]:t for t in json.loads(subprocess.check_output([cli,"tools"],timeout=15))}
    records, results = [], []
    copied = set()
    budget = 256*1024*1024

    def source(value):
        nonlocal budget
        require(isinstance(value,str), "Expected a filename or @alias")
        rec = None
        if value.startswith("@"):
            rec = aliases.get(value[1:])
            require(rec is not None, "Unknown alias "+value)
            value = rec["file"]
        require(valid(value), "Invalid input or unsupported extension")
        if value not in copied:
            file = root/value
            budget -= normal(file).st_size
            require(budget>=0, "Batch exceeds 256 MiB")
            shutil.copyfile(file,stage/value)
            copied.add(value)
        if rec:
            require(digest(stage/value)==rec["sha256"], "Asset changed outside project: "+value)
        return value

    for i, step in enumerate(steps,1):
        try:
            require(isinstance(step,dict) and step.keys()<= {"tool","arguments","as","tags"}, "Invalid step")
            tool = step["tool"]
            if not tool.startswith("voxelier_"):
                tool = "voxelier_"+tool
            visual = tool=="voxelier_vision" and vision is not None
            require(visual or tool in tools and tool not in ("voxelier_files","voxelier_doctor","voxelier_catalog"),
                    "Expected a native asset tool")
            a = dict(step["arguments"])
            require(visual or a.keys()==set(tools[tool]["inputSchema"]["required"]), "Check arguments with voxelier tools")
            notify(i-1,len(steps),tool)
            if visual:
                require("source" in a and "output" in a, "Vision requires source and output")
            if "source" in a:
                a["source"] = source(a["source"])
            if "sources" in a:
                require(isinstance(a["sources"],list) and len(a["sources"])<=256,"Invalid sources")
                a["sources"] = [source(v) for v in a["sources"]]
            if "style" in a and (a["style"].startswith("@") or "." in a["style"]):
                a["style"] = source(a["style"])
            if "plan" in a:
                a["plan"] = json.loads(json.dumps(a["plan"]))
                for view in a["plan"]["views"].values():
                    for key in ("image","depth"):
                        if key in view:
                            view[key] = source(view[key])
            if "output" in a:
                file = a["output"]
                require(valid(file) and not os.path.lexists(root/file) and not (stage/file).exists(),
                        "Use a new simple output filename")
                alias = step.get("as", "asset_"+hashlib.sha256(file.encode()).hexdigest()[:12])
                tags = step.get("tags",[])
                require(re.fullmatch(NAME,alias) and isinstance(tags,list) and len(tags)<=12 and
                        all(isinstance(t,str) and 1<=len(t)<=40 for t in tags), "Invalid alias or tags")
            else:
                require("as" not in step and "tags" not in step,"Only outputs can have aliases or tags")
            request = stage/".args"
            payload = json.dumps(a).encode()
            require(len(payload)<=1048576, "Arguments exceed 1 MiB")
            if visual:
                data = vision(stage,a)
            else:
                request.write_bytes(payload)
                proc = subprocess.run([cli,"call",tool,request,"--root",stage],capture_output=True,timeout=180)
                require(proc.returncode==0,proc.stderr.decode(errors="replace")[:400])
                data = json.loads(proc.stdout)
            result = dict(tool=tool)
            if "output" in a:
                size = normal(stage/file).st_size
                budget -= size
                require(budget>=0, "Batch exceeds 256 MiB")
                record = dict(file=file, alias=alias, tags=tags, sha256=digest(stage/file))
                records.append(record)
                aliases[alias] = record
                copied.add(file)
                result.update(record)
            result["summary"] = {k:v for k,v in data.items() if k in
                ("size","voxels","floating","components","triangles","meanIoU","score","colors","frames","edits","reviewHoldout")}
            results.append(result)
        except Exception as exc:
            raise ValueError(f"Step {i}: {exc}") from exc
    require(records,"Include at least one output in a batch")
    return records,results


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--voxelier", type=Path, required=True)
    parser.add_argument("action", choices=["batch","project","search"])
    parser.add_argument("request", type=Path)
    options = parser.parse_args()
    try:
        def progress(done,total,message):
            print(json.dumps(dict(done=done,total=total,message=message)),file=sys.stderr,flush=True)
        inputs = json.loads(options.request.read_bytes())
        answer = execute(options.root.resolve(strict=True),options.voxelier.resolve(strict=True),
                         PROJECT if options.action=="project" else "voxelier_"+options.action,inputs,progress)
        if options.action == "batch":
            progress(len(answer["steps"]),len(answer["steps"]),"committed")
        print(json.dumps(answer))
    except Exception as exc:
        print(json.dumps({"error":str(exc)}),file=sys.stderr)
        sys.exit(1)
