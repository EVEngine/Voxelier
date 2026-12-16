"""Turn an orthographic 2x2 sheet into a Voxelier plan. No network unless --endpoint is passed."""
import argparse
import base64
import io
import json
import os
from pathlib import Path
import subprocess
import urllib.parse
import urllib.request

from PIL import Image


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def generate(endpoint, model, subject):
    uri = urllib.parse.urlsplit(endpoint)
    if not uri.hostname or uri.username or uri.password or uri.fragment or uri.query:
        raise ValueError("Provide an endpoint without credentials, query or fragment")
    if uri.scheme != "https" and not (uri.scheme == "http" and uri.hostname in ("localhost", "127.0.0.1", "::1")):
        raise ValueError("HTTPS required outside loopback")
    prompt = (
        "Draw a square 2 by 2 orthographic turnaround sheet of " + subject +
        ". Top left front, top right right-side profile facing left, bottom left back, "
        "bottom right left-side profile facing right. Identical proportions, outfit and colors. "
        "Align every view to the same baseline, vertical center and pixel scale in its tile. "
        "Pure white background, clear margins, no perspective, shadows, borders, labels or text."
    )
    payload = dict(model=model, prompt=prompt, n=1, size="1024x1024", response_format="b64_json")
    headers = {"Content-Type": "application/json"}
    key = os.environ.get("VOXELIER_IMAGE_KEY")
    if key:
        headers["Authorization"] = "Bearer " + key
    request = urllib.request.Request(endpoint, json.dumps(payload).encode(), headers)
    with urllib.request.build_opener(NoRedirect()).open(request, timeout=180) as response:
        body = response.read(48*1024*1024+1)
    if len(body) > 48*1024*1024:
        raise ValueError("Image response too large")
    return base64.b64decode(json.loads(body)["data"][0]["b64_json"], validate=True)


def main():
    p = argparse.ArgumentParser()
    source = p.add_mutually_exclusive_group(required=True)
    source.add_argument("--sheet", type=Path)
    source.add_argument("--endpoint", help="Explicit image generation endpoint. Sends the text prompt only.")
    p.add_argument("--prompt")
    p.add_argument("--model")
    p.add_argument("--steps", type=int, choices=range(1, 7))
    p.add_argument("--category", choices=("character", "building", "plant", "prop"))
    p.add_argument("--edge", type=int, default=64)
    p.add_argument("--tolerance", type=int, default=32)
    p.add_argument("--voxelier", default="voxelier")
    p.add_argument("--prepare-only", action="store_true")
    p.add_argument("destination", type=Path)
    args = p.parse_args()
    if not 2 <= args.edge <= 256 or not 0 <= args.tolerance <= 255:
        p.error("edge must be 2..256 and tolerance 0..255")
    if args.steps and not args.category:
        p.error("--steps requires --category")
    if args.category and not 16 <= args.edge <= 96:
        p.error("category mode requires edge 16..96")
    if args.endpoint and not (args.model and args.prompt):
        p.error("generation requires --model and --prompt")
    dest = args.destination.resolve()
    if dest.exists() or dest.is_symlink():
        p.error("choose a new output directory")
    if args.sheet and args.sheet.stat().st_size > 32*1024*1024:
        p.error("sheet exceeds 32 MiB")
    raw = args.sheet.read_bytes() if args.sheet else generate(args.endpoint, args.model, args.prompt)
    with Image.open(io.BytesIO(raw), formats=("PNG", "JPEG")) as image:
        if image.width != image.height or image.width % 2 or image.width > 4096:
            p.error("expected square sheet with an even edge up to 4096")
        sheet = image.convert("RGBA")
    dest.mkdir()
    sheet.save(dest/"sheet.png")
    plan = {"size": [args.edge]*3, "views": {}}
    half = sheet.width // 2
    for i, label in enumerate(("front", "right", "back", "left")):
        x, y = i % 2 * half, i // 2 * half
        tile = sheet.crop((x,y,x+half,y+half))
        filename = label+".png"
        tile.save(dest/filename)
        plan["views"][label] = {"image": filename, "tolerance": args.tolerance}
    recipe = dest/"views.json"
    recipe.write_text(json.dumps(plan,indent=2),encoding="utf8")
    if not args.prepare_only:
        command = (["author", dest/"sheet.png", dest/"result.vox", args.category, str(args.edge)]
                   if args.category else ["reconstruct", recipe, dest/"result.vox"])
        if args.steps:
            command = ["iterate", *command[1:], str(args.steps)]
        result = subprocess.check_output([args.voxelier, *command], timeout=180)
        report = json.loads(result)
        (dest/"report.json").write_text(json.dumps(report,indent=2),encoding="utf8")
        print(json.dumps(report if args.category else report["after"]))


if __name__ == "__main__":
    main()
