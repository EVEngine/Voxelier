"""Local shared Atlas editor. The browser and MCP use the same serialized operations."""

import argparse
import os
import placement
import dynamics
import base64
import json
import math
import secrets
import subprocess
import tempfile
import threading
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import atlas
import revisions
import world
from atlas import require
from live_preview import executable
from world_formats import parse_vox


def ray_box(eye, direction, box):
    near, far = 0.5, 50000
    for j, d in enumerate(direction):
        low, high = box[j] - eye[j], box[j + 3] - eye[j]
        if abs(d) < 1e-10:
            if not low <= 0 < high:
                return None
        else:
            a, b = low / d, high / d
            near = max(near, min(a, b))
            far = min(far, max(a, b))
        if near >= far:
            return None
    return near, far


def unit(v):
    length = math.hypot(*v)
    require(length > 1e-7, "invalid camera")
    return [x / length for x in v]


def cross(a, b):
    x, y, z = a
    i, j, k = b
    return [y * k - z * j, z * i - x * k, x * j - y * i]


def ray(cam, u, v):
    require(0 <= u <= 1 and 0 <= v <= 1, "expected normalized image coordinates")
    f = unit([b - a for a, b in zip(cam["eye"], cam["target"])])
    right = unit(cross(f, [0, 1, 0] if math.hypot(*f[:2]) < 0.01 else [0, 0, 1]))
    up = cross(right, f)
    h = math.tan(math.radians(cam["fov"]) / 2)
    return [
        a + h * ((u * 2 - 1) * 1.5 * b + (1 - 2 * v) * c)
        for a, b, c in zip(f, right, up)
    ]


def corners(box):
    return [box[:3], box[3:]]


def union(a, b):
    return tuple((min if j < 3 else max)(x, y) for j, (x, y) in enumerate(zip(a, b)))


def camera(eye, target):
    require(
        all(
            isinstance(v, list)
            and len(v) == 3
            and all(type(x) in (int, float) and abs(x) < 50000 for x in v)
            for v in (eye, target)
        )
        and math.dist(eye, target) > 1,
        "invalid camera",
    )
    return dict(eye=eye, target=target, fov=50, radius=460, detail=1000)


class Scene:
    def __init__(self, root, name):
        self.folder = revisions.directory(root, name)
        self.name = name
        data = json.loads(atlas.readfile(self.folder / "manifest.json"))
        self.nodes = data["instances"]
        self.models = data["assets"]
        self.size = data["size"]
        self.boxes = {
            key: atlas.bounds(self.models[node["asset"]], node)
            for key, node in self.nodes.items()
        }
        self.cells = lru_cache(maxsize=24)(self.load)

    def load(self, asset):
        folder = self.folder / "assets"
        require(folder.resolve() == folder, "invalid assets")
        raw = atlas.readfile(folder / (world.ident(asset) + ".vox"))
        require(atlas.sha(raw) == self.models[asset][".vox"], "modified prefab")
        model = parse_vox(raw)
        x, y, z = model["size"]
        require(max(x, y, z) <= 256, "invalid prefab")
        cells = bytearray(x * y * z)
        data = model["xyz"]
        for n in range(0, len(data), 4):
            i, j, k = data[n : n + 3]
            cells[(k * y + j) * x + i] = 1
        return cells, x, y

    def pick(self, cam, visible, u, v, with_cell=False):
        eye = cam["eye"]
        d = ray(cam, u, v)
        hits = []
        for name, box in self.boxes.items():
            pair = ray_box(eye, d, box)
            if pair:
                hits.append((*pair, name))
        best = 50000
        chosen = cell = None
        for start, end, key in sorted(hits):
            if start >= best:
                break
            obj = self.nodes[key]
            cells, w, h = self.cells(obj["asset"])
            # Walk voxel boundaries so empty windows and rotated prefabs remain pickable.
            t = start
            while t < min(end, best):
                p = [math.floor(a + (t + 1e-7) * b) for a, b in zip(eye, d)]
                i, j, k = [a - b for a, b in zip(p, obj["at"])]
                x, y = ((i, j), (j, -1 - i), (-1 - i, -1 - j), (-1 - j, i))[
                    obj["turns"]
                ]
                if f"{p[0]//128}_{p[1]//128}" in visible and cells[(k * h + y) * w + x]:
                    chosen, best, cell = key, t, p
                    break
                t = max(
                    t + 1e-7,
                    min(
                        (a + int(b > 0) - c) / b
                        for a, b, c in zip(p, d, eye)
                        if abs(b) > 1e-10
                    ),
                )
        return (chosen, cell) if with_cell else chosen


class View:
    def __init__(self, root, cli):
        self.tmp = tempfile.TemporaryDirectory()
        self.proc = subprocess.Popen(
            [executable(cli), root, self.tmp.name],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        )
        self.key = None

    def render(self, request):
        if self.key != request:
            print(
                json.dumps(request, allow_nan=False), file=self.proc.stdin, flush=True
            )
            report = json.loads(self.proc.stdout.readline())
            require("error" not in report, report.get("error"))
            self.png = base64.b64encode(
                (Path(self.tmp.name) / "frame.png").read_bytes()
            ).decode()
            self.report = report
            self.key = request
        return self.png, self.report

    def close(self):
        self.proc.stdin.close()
        try:
            self.proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()
        self.proc.stdout.close()
        self.tmp.cleanup()


class Session:
    def __init__(self, root, cli):
        self.root = root.resolve()
        self.cli = cli.resolve()
        self.lock = threading.RLock()
        self.picked = self.scene = self.server = self.selected = self.edited = None
        self.views = {}
        self.preview = None
        self.seq = 0
        self.last = "Ready"

    def close(self):
        if self.server:
            self.server.shutdown()
            self.server.server_close()
        with self.lock:
            self.discard()
            self.reset_views()

    def reset_views(self):
        for view in self.views.values():
            view.close()
        self.views.clear()

    def discard(self):
        if self.preview:
            self.reset_views()
            self.cam = self.previous_camera
            self.preview = None
            self.stage.cleanup()

    def drop(self, q, actor):
        if q["action"] == "simulate":
            report, patch, frames = dynamics.simulate(self.scene, self.cli, q["batch"])
        else:
            require(
                self.selected and self.selected == q["id"], "select the object first"
            )
            report, patch = placement.plan(
                self.scene, self.selected, q["at"], q.get("copy")
            )
        output = world.ident(q["output"])
        require(not os.path.lexists(self.root / output), "version already exists")
        stage = tempfile.TemporaryDirectory(dir=self.root, prefix=".placement-")
        try:
            result = revisions.publish(
                self.root,
                self.cli,
                self.scene.name,
                output,
                dict(action="edit", author=actor, patch=patch),
                stage_root=Path(stage.name),
            )
            require(result.get("published"), str(result)[:300])
            draft = Scene(Path(stage.name), output)
            for name, node in patch["put"].items():
                require(draft.nodes[name]["at"] == node["at"], "placement was adjusted")
            if "bodies" in report:
                (draft.folder / "rigid.json").write_bytes(
                    atlas.pack(dict(batch=q["batch"], report=report, frames=frames))
                )
        except Exception:
            stage.cleanup()
            raise
        self.reset_views()
        self.stage = stage
        self.previous_camera = self.cam
        self.preview = draft
        self.report = dict(report, output=output, author=actor)
        self.parent = result["revision"]["parents"][self.scene.name]
        box = draft.boxes[report["id"]]
        if "bodies" in report:
            self.focus_effect(None)
            return
        self.focus(box)
        # Nearby buildings can hide a low object from the fixed east camera.
        # Pick from candidate cameras using the same voxel ray as the inspector.
        target = self.cam["target"]
        scale = max(b - a for a, b in zip(*corners(box)))
        regions = json.loads(atlas.readfile(draft.folder / "atlas.json"))["regions"]
        self.side_offset = [3.6, 0, 0.55]
        for offset in (
            [3.6, 0, 0.55],
            [-3.6, 0, 0.55],
            [0, 3.6, 0.55],
            [0, -3.6, 0.55],
            [2.5, 0, 2],
            [-2.5, 0, 2],
            [0, -2.5, 2],
        ):
            candidate = camera([v + d * scale for v, d in zip(target, offset)], target)
            if draft.pick(candidate, regions, 0.5, 0.5) == report["id"]:
                self.side_offset = offset
                break
        self.side_offset = [v * scale for v in self.side_offset]
        self.cam = camera(
            [
                target[0] + scale * 1.2,
                target[1] - scale * 3.6,
                target[2] + scale * 1.65,
            ],
            target,
        )

    def focus_effect(self, key):
        require(self.preview and "bodies" in self.report, "no pending batch")
        groups = {g["id"]: g["members"] for g in self.report.get("effects", [])}
        require(key is None or key in groups, "unknown effect")
        names = self.report["order"] if key is None else groups[key]
        box = self.preview.boxes[names[0]]
        for name in names[1:]:
            box = union(box, self.preview.boxes[name])
        target = [(a + b) / 2 for a, b in zip(*corners(box))]
        size = max(b - a for a, b in zip(*corners(box)))
        x, y, z = target
        self.side_offset = [size * 1.4, 0, size * 0.88]
        self.cam = camera([x + size * 0.4, y - size * 0.95, z + size * 1.1], target)

    def confirm(self):
        require(self.preview, "no drop to publish")
        output = self.preview.name
        dest = self.root / output
        require(not os.path.lexists(dest), "version already exists")
        require(
            revisions.load(self.scene.folder)[1]["state"] == self.parent, "base changed"
        )
        self.reset_views()
        self.preview.folder.rename(dest)
        cam = self.cam
        self.selected = self.report["id"]
        self.advance(output, self.report["author"])
        self.cam = cam

    def focus(self, box):
        target = [(a + b) / 2 for a, b in zip(*corners(box))]
        size = max(b - a for a, b in zip(*corners(box)))
        self.cam = camera(
            [target[0] + size, target[1] - size * 2.3, target[2] + size], target
        )

    def state(self):
        obj = self.scene.nodes.get(self.selected)
        return dict(
            seq=self.seq,
            placement=self.report if self.preview else None,
            source=self.scene.name,
            selected=self.selected,
            picked=self.picked,
            node=obj,
            camera=self.cam,
            edited=self.edited,
            last=self.last,
            count=len(self.scene.nodes),
        )

    def render(self, main_only=False):
        sc = self.preview or self.scene
        target = self.cam["target"]
        size = max(34, math.dist(self.cam["eye"], target) * 1.25)
        x, y, z = target
        cameras = {"perspective": self.cam}
        if not main_only:
            cameras["plan"] = camera([x, y, z + size], target)
            offset = self.side_offset if self.preview else [size, 0, size * 0.16]
            cameras["side"] = camera([v + d for v, d in zip(target, offset)], target)
        result = self.state()
        result.update(images={}, stats={})
        for key, cam in cameras.items():
            if key not in self.views:
                self.views[key] = View(sc.folder.parent, self.cli)
            q = dict(cam, atlas=sc.name)
            if self.preview:
                if "bodies" not in self.report:
                    q["selection"] = corners(sc.boxes[self.report["id"]])
            elif self.selected:
                q["selection"] = corners(sc.boxes[self.selected])
            if self.edited and not self.preview:
                q["edited"] = corners(self.edited)
            png, info = self.views[key].render(q)
            result["images"][key] = png
            result["stats"][key] = dict(
                camera=cam,
                visible=info["visible"],
                ms=info["ms"],
                uploads=info["uploads"],
                frame=info["frame"],
            )
        return result

    def advance(self, output, actor):
        self.discard()
        new = Scene(self.root, output)
        changed = [
            n
            for n in self.scene.nodes.keys() | new.nodes.keys()
            if self.scene.nodes.get(n) != new.nodes.get(n)
            or self.scene.models[new.nodes[n]["asset"]][".vox"]
            != new.models[new.nodes[n]["asset"]][".vox"]
        ]
        self.edited = None
        for name in changed:
            for scene in (self.scene, new):
                box = scene.boxes.get(name)
                if box:
                    self.edited = union(self.edited, box) if self.edited else box
        self.scene.cells.cache_clear()
        self.scene = new
        self.picked = None
        if self.selected not in new.nodes:
            self.selected = None
        self.seq += 1
        self.last = f"{actor} · {len(changed)} changed · {output}"

    def follow(self, source, result):
        with self.lock:
            if self.scene and self.scene.name == source and result.get("published"):
                self.advance(result["output"], "Agent")

    def command(self, q, actor="Agent"):
        with self.lock:
            op = q.get("action", "state")
            if op == "open":
                require(actor == "Agent" and not self.scene, "session already open")
                sc = Scene(self.root, q["source"])
                a, b, c = sc.size
                cam = q.get(
                    "camera",
                    dict(
                        eye=[a * 0.52, b * 0.16, b * 0.30],
                        target=[a * 0.405, b * 0.423, 9],
                    ),
                )
                self.cam = camera(cam["eye"], cam["target"])
                self.scene = sc
                self.seq += 1
                self.listen()
            require(self.scene, "open an Atlas first")
            sc = self.scene
            if op == "state":
                return self.state()
            if op == "search":
                term = q["query"].lower()
                return dict(
                    names=[
                        n
                        for n, o in sc.nodes.items()
                        if term in n.lower() or term in o["asset"].lower()
                    ][:40]
                )
            if op not in ("open", "frames"):
                require(q.get("seq") == self.seq, "stale view, refresh before editing")
                require(
                    not self.preview or op in ("camera", "confirm", "cancel", "effect"),
                    "confirm or cancel the pending drop first",
                )
                if op in ("drop", "simulate"):
                    self.drop(q, actor)
                elif op == "effect":
                    self.focus_effect(q.get("id"))
                elif op == "confirm":
                    self.confirm()
                elif op == "cancel":
                    require(self.preview, "no drop to cancel")
                    self.discard()
                elif op == "camera":
                    self.cam = camera(q["eye"], q["target"])
                elif op == "pick":
                    v = self.views.get(q.get("view", "perspective"))
                    require(
                        v
                        and v.key
                        and v.key["atlas"] == sc.name
                        and v.report["frame"] == q["frame"],
                        "refresh this view",
                    )
                    self.selected, self.picked = sc.pick(
                        v.key, set(v.report["visible"]), q["u"], q["v"], True
                    )
                elif op == "locate":
                    require(q["id"] in sc.nodes, "unknown instance")
                    self.picked = None
                    self.selected = q["id"]
                    self.focus(sc.boxes[self.selected])
                elif op == "changes":
                    require(self.edited, "no changes in this session")
                    self.focus(self.edited)
                elif op == "move":
                    name = world.ident(q["id"])
                    require(name == self.selected, "select the object first")
                    at = q["at"]
                    require(
                        len(at) == 3 and all(type(v) == int for v in at),
                        "expected integer XYZ",
                    )
                    node = dict(sc.nodes[name], at=at)
                    box = union(
                        sc.boxes[name], atlas.bounds(sc.models[node["asset"]], node)
                    )
                    x, y, _, r, s, _ = box
                    patch = dict(put={name: node}, area=[x, y, r - x, s - y])
                    output = world.ident(q["output"])
                    result = revisions.publish(
                        self.root,
                        self.cli,
                        sc.name,
                        output,
                        dict(action="edit", author=actor, patch=patch),
                    )
                    require(result.get("published"), str(result)[:300])
                    self.advance(output, actor)
                else:
                    raise ValueError("unknown editor action")
                if op not in ("move", "confirm"):
                    self.seq += 1
            try:
                return self.render(
                    op == "camera" and actor == "Human" and self.seq % 5 != 0
                )
            except Exception as exc:
                if op in ("move", "drop", "simulate", "confirm"):
                    return dict(self.state(), previewError=str(exc))
                raise

    def listen(self):
        session = self
        token = secrets.token_urlsafe(32)

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def reply(self, code, data, mime="application/json"):
                self.send_response(code)
                self.send_header("Content-Type", mime)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.send_header(
                    "Content-Security-Policy",
                    "default-src 'none'; img-src data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'",
                )
                self.end_headers()
                try:
                    self.wfile.write(data)
                except ConnectionError:
                    pass

            def do_GET(self):
                if self.path != "/" or self.headers.get("Host") != host:
                    return self.send_error(404)
                self.reply(
                    200,
                    Path(__file__).with_name("editor.html").read_bytes(),
                    "text/html; charset=utf-8",
                )

            def do_POST(self):
                if (
                    self.path != "/api"
                    or self.headers.get("Host") != host
                    or self.headers.get("Origin") != "http://" + host
                    or self.headers.get("X-Session") != token
                ):
                    return self.send_error(403)
                try:
                    n = int(self.headers["Content-Length"])
                    require(0 < n <= 65536, "invalid length")
                    response = session.command(json.loads(self.rfile.read(n)), "Human")
                except Exception as exc:
                    return self.reply(409, atlas.pack(dict(error=str(exc)[:400])))
                self.reply(200, atlas.pack(response))

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        host = "127.0.0.1:" + str(self.server.server_port)
        self.url = "http://" + host + "/#" + token
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def invoke(self, types, q):
        result = self.command(q)
        images = result.pop("images", {})
        result["url"] = self.url
        return types.CallToolResult(
            structuredContent=result,
            content=[types.TextContent(type="text", text=json.dumps(result))]
            + [
                types.ImageContent(type="image", mimeType="image/png", data=value)
                for value in images.values()
            ],
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("source")
    parser.add_argument("--voxelier", type=Path, required=True)
    parser.add_argument(
        "--browser",
        action="store_true",
        help="Open the local editor in the default browser",
    )
    args = parser.parse_args()
    editor = Session(args.root, args.voxelier)
    try:
        editor.command(dict(action="open", source=args.source))
        print(editor.url, flush=True)
        if args.browser:
            import webbrowser

            webbrowser.open(editor.url)
        while True:
            threading.Event().wait(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        editor.close()
