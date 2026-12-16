"""Optional loopback contract test. Never sends requests outside the machine."""
import base64
import http.server
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
from PIL import Image

cli=Path(sys.argv[1]).resolve()
repo=Path(__file__).resolve().parents[1]


class Service(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        body=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        assert body["model"]=="fixture" and "scout" in body["prompt"]
        assert self.headers.get("Authorization")=="Bearer dummy"
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps({"data":[{"b64_json":encoded}]}).encode())


with tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp)
    sheet=Image.new("RGBA",(32,32),"white")
    subprocess.run([cli,"build",repo/"examples/scout.nut",root/"actor.vox"],check=True)
    for i,name in enumerate(("front","right","back","left")):
        subprocess.run([cli,"project",root/"actor.vox",root/(name+".png"),name,"color"],check=True)
        with Image.open(root/(name+".png")) as im:
            sheet.alpha_composite(im,(16*(i%2)+((16-im.width+(1 if i>=2 else 0))//2),16*(i//2)))
    sheet.save(root/"sheet.png")
    encoded=base64.b64encode((root/"sheet.png").read_bytes()).decode()
    with http.server.HTTPServer(("127.0.0.1",0), Service) as server:
        threading.Thread(target=server.serve_forever,daemon=True).start()
        try:
            base=[sys.executable,repo/"tools/generate_views.py","--edge","16","--voxelier",cli]
            subprocess.run([*base,"--endpoint",f"http://127.0.0.1:{server.server_port}/generate",
                            "--prompt","scout","--model","fixture",root/"remote"],check=True,
                           env=dict(os.environ,VOXELIER_IMAGE_KEY="dummy",NO_PROXY="127.0.0.1"),timeout=45)
            subprocess.run([*base,"--sheet",root/"sheet.png",root/"local"],check=True,timeout=45)
            assert json.loads((root/"local/report.json").read_text())["after"]["agreement"]==1
            assert (root/"local/result.vox").read_bytes()==(root/"remote/result.vox").read_bytes()
        finally:
            server.shutdown()
    print("Loopback provider and local sheet produced identical VOX.")
