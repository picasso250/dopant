"""Run the native page pipeline without a desktop or external web access."""
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import os
import subprocess
import tempfile
import threading
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]
EXT = ".exe" if os.name == "nt" else ""
BUILD = ROOT / "build"
PAGE = b"""<html><head><title>Fixture</title></head><body>
<button id="go">Update</button><p id="out">empty</p>
<script>
document.addEventListener('DOMContentLoaded', () => {
    document.addEventListener('click', e => {
        if (e.target.closest('#go')) {
            document.title = 'A & B';
            document.querySelector('#out').textContent = '<safe>';
        }
    });
});
</script></body></html>"""


class Fixture(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/":
            self.send_response(302)
            self.send_header("Location", "/page")
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(PAGE)))
        self.end_headers()
        self.wfile.write(PAGE)


def main():
    exe = BUILD / ("dbrowse-cli" + EXT)
    subprocess.run([BUILD / ("dopant" + EXT), "build", "-o", exe, "experiments/dbrowse/cli"],
                   cwd=ROOT, check=True, timeout=90)
    with tempfile.TemporaryDirectory(dir=BUILD) as folder:
        snapshot = Path(folder) / "snapshot.svg"

        def check(url, title, text, *ids):
            cmd = [exe, url, "--width", "560", "--svg", snapshot]
            for node in ids:
                cmd.extend(["--click", node])
            out = subprocess.check_output(cmd, cwd=ROOT, timeout=30, encoding="utf8",
                                          env=dict(os.environ, NO_PROXY="127.0.0.1", no_proxy="127.0.0.1"))
            assert "SCRIPTS: 1 (errors=0)" in out and "STATUS: 200" in out, out
            root = ET.parse(snapshot).getroot()
            assert root.attrib["width"] == "560" and root.findtext("{*}title") == title, out
            assert text in " ".join(root.itertext()), out
            assert all(node.tag.split("}")[-1] in ("svg", "title", "rect", "text") for node in root.iter())
            print("PASS", url, title)

        check("about:home", "dbrowse (2)", "Dynamic", "btn-inc", "btn-add", "btn-inc")
        local = Path(folder) / "page with spaces.html"
        local.write_bytes(PAGE)
        check(local.as_uri(), "A & B", "<safe>", "go")
        with HTTPServer(("127.0.0.1", 0), Fixture) as server:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                check(f"http://127.0.0.1:{server.server_port}/", "A & B", "<safe>", "go")
            finally:
                server.shutdown()


if __name__ == "__main__":
    main()
