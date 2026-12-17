"""Offline Voxelier creation benchmark. Python standard library only."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import tempfile

DATA = Path(__file__).resolve().parents[1] / "benchmark/v1"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path, obj):
    path.write_text(json.dumps(obj, indent=2) + "\n", encoding="utf8")


def check(condition, message):
    if not condition:
        raise ValueError(message)


def cells(path):
    data = path.read_bytes()
    check(data[:4] == b"VOX " and data[8:12] == b"MAIN", path)
    pos = 20
    while pos < len(data):
        chunk, length, children = struct.unpack_from("<4sII", data, pos)
        pos += 12
        if chunk == b"XYZI":
            count, = struct.unpack_from("<I", data, pos)
            check(length == 4 + 4 * count, path)
            result = {(x, y, z): c for x, y, z, c in
                      struct.iter_unpack("4B", data[pos+4:pos+length])}
            check(len(result) == count > 0, path)
            return result
        pos += length + children
    raise ValueError(path)


def evaluate(args, out):
    spec = json.loads((DATA/"manifest.json").read_text(encoding="utf8"))
    rows = []
    if args.vision:
        import vision
        clip = vision.Clip(args.vision)
        goals = json.loads((Path(__file__).with_name("vision_goals.json")).read_text(encoding="utf8"))

    def run(*cmd, reject=False):
        p = subprocess.run([args.voxelier, *cmd], capture_output=True, timeout=180)
        if reject:
            check(p.returncode != 0, cmd)
            return
        check(p.returncode == 0, (cmd, p.stderr[-600:]))
        return json.loads(p.stdout)

    for case in spec["cases"]:
        name, kind = case["id"], case["category"]
        sheet = DATA/(name+".png")
        check(digest(sheet) == case["sha256"], sheet)
        for edge in spec["edges"]:
            folder = out/f"{name}-{edge}"
            folder.mkdir()
            vox, glb = folder/"model.vox", folder/"model.glb"
            command = "iterate" if args.steps else "author"
            params = [kind, str(edge)] + ([str(args.steps)] if args.steps else [])
            report = run(command, sheet, vox, *params)
            repeat = folder/"second.vox"
            again = run(command, sheet, repeat, *params)
            for result in (report, again):
                result["output"] = Path(result["output"]).name
            again["output"] = report["output"]
            check(digest(vox) == digest(repeat) and report == again, "unstable reconstruction")
            repeat.unlink()
            if args.vision:
                initial = folder/"fitted.vox"
                vox.rename(initial)
                selected, result = vision.direct(clip, run, sheet, initial, dict(report, category=kind),
                                                 folder/"vision", goals[kind], 2)
                vox.write_bytes(selected.read_bytes())
                with tempfile.TemporaryDirectory(dir=folder) as tmp:
                    repeated, replay = vision.direct(clip, run, sheet, initial, dict(report, category=kind),
                                                     Path(tmp)/"vision", goals[kind], 2)
                    check(digest(repeated) == digest(vox) and replay == result, "vision replay drift")
                first_labels = {}
                for label in report["parts"]:
                    first_labels.update(dict.fromkeys(cells(folder/"vision"/(label+".vox")), label))
                proposal_front = vision.rays(first_labels)[2]
                updated = run("part", vox, folder/"all.vox", kind, "all")
                report["parts"] = updated["parts"]
                report["voxels"] = updated["voxels"]
            model = cells(vox)
            check(len(model) == report["voxels"], vox)
            analysis = run("analyze", vox)
            mesh = run("game", vox, glb, "0")
            data = glb.read_bytes()
            check(struct.unpack_from("<4sII", data) == (b"glTF", 2, len(data)), glb)
            length, tag = struct.unpack_from("<I4s", data, 12)
            doc = json.loads(data[20:20+length])
            indices = sum(doc["accessors"][p["indices"]]["count"]
                          for m in doc["meshes"] for p in m["primitives"])
            check(tag == b"JSON" and indices == mesh["triangles"] * 3 > 0, glb)
            labels = {}
            for label, count in report["parts"].items():
                part = folder/(label+".vox")
                run("part", vox, part, kind, label)
                subset = cells(part)
                check(len(subset) == count and all(p not in labels and model.get(p) == v
                                                   for p, v in subset.items()), part)
                labels.update(dict.fromkeys(subset, label))
            check(labels.keys() == model.keys(), "incomplete partition")
            w, _, h = report["size"]
            front = {}
            for x, y, z in model:
                key = (x, z)
                if key not in front or y < front[key][1]:
                    front[key] = (x, y, z)
            mats = {m["id"]: m["type"] for m in report["materials"]}
            probes = []
            for u, v, expected, *material in case["frontProbes"]:
                point = front.get((int(u*w), int(v*h)))
                label = labels.get(point)
                mat = mats.get(model.get(point))
                probes.append(dict(point=point, label=label, expected=expected, type=mat,
                                   expectedType=material, hit=label == expected,
                                   materialHit=mat in material if material else None))
            opposite = list(report["opposite"].values())
            row = dict(case=name, edge=edge, voxels=len(model), triangles=mesh["triangles"],
                       meanIoU=report["meanIoU"], viewIoU=min(report["viewIoU"].values()),
                       rawOppositeIoU=min(v["rawIoU"] for v in opposite),
                       oppositeIoU=min(v["alignedIoU"] for v in opposite),
                       largestFraction=max(d["voxels"] for d in analysis["details"])/len(model),
                       components=analysis["components"], floating=analysis["floating"],
                       hits=sum(p["hit"] for p in probes),
                       materialHits=sum(p["materialHit"] is True for p in probes),
                       materialTotal=sum(p["materialHit"] is not None for p in probes),
                       sha256=digest(vox))
            if args.steps:
                base = folder/"initial.vox"
                baseline = run("author", sheet, base, kind, str(edge))
                original = cells(base)
                check(original.keys() >= model.keys(), "unexpected added geometry")
                for axis in (0, 1):
                    def mask(points):
                        return {(p[axis], p[2]) for p in points}
                    check(mask(original) == mask(model), "changed silhouette")
                check(baseline["viewIoU"] == report["viewIoU"], "IoU regression")
                trace = report["feedback"]
                last = trace["before"]
                for trial in trace["trials"]:
                    if trial["accepted"]:
                        score = trial["score"]
                        check(score["rgbMAE"] < last["rgbMAE"] and
                              all(score["views"][k] <= v for k, v in last["views"].items()),
                              "accepted a worse render")
                        last = score
                check(last == trace["after"], "failed rollback")
                if args.vision:
                    row.update(goalBefore=result["before"]["goal"], goalAfter=result["after"]["goal"],
                               holdoutBefore=result["before"]["holdout"], holdoutAfter=result["after"]["holdout"],
                               refBefore=result["before"]["reference"], refAfter=result["after"]["reference"],
                               visionRemoved=len(cells(initial))-len(model), inferred=result["inferred"],
                               hidden=result["hidden"], categoryHit=next(iter(result["categoryScores"])) == kind,
                               acceptedEdits=sum(t["accepted"] for t in result["trials"]))
                    for probe, (u, v, *_) in zip(probes, case["frontProbes"]):
                        region = first_labels.get(proposal_front.get((int(u*w), int(v*h))))
                        probe["clipLabel"] = result["proposals"].get(region, {}).get("prediction")
                    row["clipPartHits"] = sum(p["clipLabel"] == vision.canonical(p["expected"])
                                              for p in probes)
                    row.update(maskedHits=result["maskedSurface"]["hits"],
                               maskedPredicted=result["maskedSurface"]["predicted"],
                               maskedEligible=result["maskedSurface"]["eligible"])
                    check(result["after"]["goal"] >= result["before"]["goal"], "goal regression")
                    check(result["after"]["reference"] >= result["before"]["reference"]-.005, "drift")
                row.update(beforeMAE=trace["before"]["rgbMAE"], afterMAE=last["rgbMAE"],
                           removed=len(original)-len(model), accepted=trace["accepted"],
                           recolored=sum(original[p] != v for p, v in model.items()))
                if args.vision:
                    # The unlit fitting metric precedes the CLIP-guided art pass.
                    row["fittedMAE"] = row.pop("afterMAE")
            flags = [key for key, threshold in spec["criteria"].items()
                     if row[key[3].lower()+key[4:]] < threshold]
            flags.extend(sorted(set(case["parts"]) - report["parts"].keys()))
            if row["hits"] < len(probes):
                flags.append("partProbe")
            if row["materialHits"] < row["materialTotal"]:
                flags.append("materialProbe")
            row["review"] = ",".join(flags)
            rows.append(row)
            save(folder/"report.json", dict(summary=row, reconstruction=report, analysis=analysis,
                                            export=mesh, probes=probes))
            if args.render and edge == 48:
                render = run("render", vox, "--output", folder/"preview.png", "--device", args.device,
                             "--size", "512", "--renderer", "pathtrace", "--samples", "128",
                             "--view", "three-quarter")
                save(folder/"render.json", render)
            print(name, edge, round(row["meanIoU"], 4), row["review"] or "pass")
    if args.check:
        check(all(r["meanIoU"] >= spec["criteria"]["minMeanIoU"] and
                  r["viewIoU"] >= spec["criteria"]["minViewIoU"] and
                  r["oppositeIoU"] >= spec["criteria"]["minOppositeIoU"] and
                  r["largestFraction"] >= spec["criteria"]["minLargestFraction"] and
                  r["components"] == 1 and not r["floating"] for r in rows), "geometry regression")
        check(sum(r["hits"] for r in rows) >= 46 and sum(r["materialHits"] for r in rows) >= 12,
              "probe regression")
        if args.steps == 6 and not args.vision:
            check(all(r["afterMAE"] < r["beforeMAE"] for r in rows), "render regression")
            check(sum(r["afterMAE"] for r in rows) < 0.9 * sum(r["beforeMAE"] for r in rows),
                  "insufficient render improvement")
        bad = out/"bad.png"
        bad.write_bytes(b"invalid")
        target = out/"bad.vox"
        for source, category, size in [(bad, kind, "48"), (sheet, "invalid", "48"), (sheet, kind, "97")]:
            run("author", source, target, category, size, reject=True)
            check(not target.exists(), target)
        run("part", vox, target, kind, "unknown", reject=True)
        check(not target.exists(), target)
    save(out/"summary.json", dict(version=spec["version"], criteria=spec["criteria"], rows=rows))
    with (out/"summary.csv").open("w", newline="", encoding="utf8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    if args.strict and any(r["review"] for r in rows):
        raise SystemExit(2)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--voxelier", default="voxelier")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--output", type=Path)
    group.add_argument("--check", action="store_true")
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--steps", type=int, choices=range(1, 7), help="evaluate iterative reconstruction")
    parser.add_argument("--render", action="store_true")
    parser.add_argument("--device", choices=["gpu", "cpu", "auto"], default="auto")
    parser.add_argument("--vision", type=Path, help="local CLIP folder for art direction after --steps")
    options = parser.parse_args()
    if options.vision and not options.steps:
        parser.error("--vision requires --steps")
    if options.check:
        with tempfile.TemporaryDirectory() as temp:
            evaluate(options, Path(temp))
    else:
        options.output.mkdir(parents=True)
        evaluate(options, options.output.resolve())
