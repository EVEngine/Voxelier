"""Explicit download only. No images or prompts are sent."""
import argparse
import hashlib
from pathlib import Path
import tempfile
import urllib.request

from vision import FILES, REV

p = argparse.ArgumentParser(description=__doc__)
p.add_argument("directory", type=Path)
dest = p.parse_args().directory.resolve()
dest.mkdir(parents=True, exist_ok=True)
for name, expected in FILES.items():
    final = dest/name
    if not final.exists():
        path = "onnx/"+name if name.endswith(".onnx") else name
        url = f"https://huggingface.co/Xenova/clip-vit-base-patch32/resolve/{REV}/{path}"
        with tempfile.TemporaryDirectory(dir=dest) as tmp:
            part = Path(tmp)/name
            with urllib.request.urlopen(url, timeout=120) as response, part.open("xb") as f:
                while chunk := response.read(1024*1024):
                    if f.tell()+len(chunk) > 128*1024*1024:
                        raise ValueError("unexpected file size")
                    f.write(chunk)
            if hashlib.sha256(part.read_bytes()).hexdigest() != expected:
                raise ValueError("hash mismatch "+name)
            part.rename(final)
    if hashlib.sha256(final.read_bytes()).hexdigest() != expected:
        raise ValueError("existing model hash mismatch "+name)
    print("verified", name)
