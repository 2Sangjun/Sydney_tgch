"""Tiny local server for the game.

    python serve.py            -> http://localhost:8080
    python serve.py 9000       -> custom port

Service workers need http(s), so use this instead of opening index.html directly
when you want to install the app or test offline mode.
"""

from __future__ import annotations

import http.server
import os
import socketserver
import sys
import webbrowser
from functools import partial


class Handler(http.server.SimpleHTTPRequestHandler):
    extensions_map = {
        **http.server.SimpleHTTPRequestHandler.extensions_map,
        ".webmanifest": "application/manifest+json",
        ".js": "text/javascript; charset=utf-8",
        ".json": "application/json; charset=utf-8",
        ".jpg": "image/jpeg",
    }

    def end_headers(self) -> None:
        path = self.path.split("?")[0]
        if path.endswith(("sw.js", "manifest.webmanifest", "index.html")):
            self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, fmt: str, *args) -> None:  # quieter output
        sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))


def main() -> None:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    port = int(args[0]) if args else 8080
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    handler = partial(Handler, directory=os.getcwd())
    with socketserver.TCPServer(("", port), handler) as httpd:
        url = f"http://localhost:{port}/"
        print(f"시드니 틀린그림찾기 · {url}")
        print("종료하려면 Ctrl+C")
        if "--no-open" not in sys.argv:
            try:
                webbrowser.open(url)
            except Exception:  # noqa: BLE001
                pass
        httpd.serve_forever()


if __name__ == "__main__":
    main()
