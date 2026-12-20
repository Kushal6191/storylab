"""Local web app and one-shot JSON bridge."""
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import argparse
import json
import os
import sys

from storylab import StoryLab

MAX_REQUEST = 8192
WEB = Path(__file__).resolve().parent / "web"
ASSETS = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
          "/style.css": ("style.css", "text/css")}


def dispatch(app, raw):
    try:
        if len(raw) > MAX_REQUEST:
            raise ValueError("Request is too large.")
        request = json.loads(raw)
        if not isinstance(request, dict) or not isinstance(request.get("action"), str):
            raise ValueError("Invalid request.")
        return 200, {"data": app.call(request["action"], request.get("data", {}))}
    except RecursionError:
        return 400, {"error": "Request is too deeply nested."}
    except ValueError as exc:
        return 400, {"error": str(exc)}


def handler_for(app, demo=False):
    class Handler(BaseHTTPRequestHandler):
        def send_bytes(self, status, content, mime):
            self.send_response(status)
            self.send_header("Content-Type", mime + "; charset=utf-8")
            self.send_header("Content-Length", str(len(content)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; base-uri 'none'")
            self.end_headers()
            self.wfile.write(content)

        def do_GET(self):
            if self.path == "/config":
                self.send_bytes(200, json.dumps({"demo": demo}).encode(), "application/json")
            elif self.path in ASSETS:
                name, mime = ASSETS[self.path]
                self.send_bytes(200, (WEB / name).read_bytes(), mime)
            else:
                self.send_error(404)

        def do_POST(self):
            if self.headers.get_content_type() != "application/json":
                self.send_error(415)
                return
            if self.headers.get("Sec-Fetch-Site") == "cross-site":
                self.send_error(403)
                return
            if self.path != "/api/v1":
                self.send_error(404)
                return
            try:
                count = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                count = 0
            if not 0 < count <= MAX_REQUEST:
                self.send_error(400)
                return
            self.connection.settimeout(15)
            status, result = dispatch(app, self.rfile.read(count))
            self.send_bytes(status, json.dumps(result).encode(), "application/json")

    return Handler


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--serve", action="store_true", help="Serve the regular database")
    mode.add_argument("--demo", action="store_true", help="Serve an isolated local demo")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    if args.demo:
        from seed import demo_app
        app = demo_app()
    else:
        app = StoryLab()
    if args.serve or args.demo:
        with ThreadingHTTPServer(("127.0.0.1", args.port), handler_for(app, args.demo)) as server:
            print(f"StoryLab is running at http://127.0.0.1:{server.server_port}", flush=True)
            server.serve_forever()
    else:
        _, result = dispatch(app, sys.stdin.buffer.read(MAX_REQUEST + 1))
        print(json.dumps(result))


if __name__ == "__main__":
    main()
