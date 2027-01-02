"""Serve the automated browser checks on a new loopback origin without editing the app."""

from datetime import datetime
from pathlib import Path
import shutil
import sys
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend import HERE, planner, request, search, server


def browser_server():
    # make_server loads all assets into memory, so no temporary files need to
    # remain once it returns. The normal server never serves browser.js.
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        folder = shutil.copytree(HERE / "static", root / "static")
        shutil.copyfile(Path(__file__).with_name("browser.js"), folder / "browser.js")
        html = folder / "index.html"
        markup = html.read_text(encoding="utf-8")
        script = '<script type="module" src="/browser.js"></script>'
        html.write_text(markup.replace("</body>", script + "</body>"), encoding="utf-8")
        test_asset = {"/browser.js": ("browser.js", "text/javascript")}
        with patch.object(server, "HERE", root), patch.dict(server.STATIC, test_asset):
            return server.make_server(search.Engine(), port=0)


def main():
    now = datetime(2027, 1, 15, 18)
    with (patch.object(search, "local_now", return_value=now),
          patch.object(request, "local_now", return_value=now),
          patch.object(planner, "local_now", return_value=now),
          browser_server() as httpd):
        print(f"Open http://127.0.0.1:{httpd.server_port} in a fresh private window.", flush=True)
        print("The page runs the checks automatically. Press Ctrl+C to stop the server.", flush=True)
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
