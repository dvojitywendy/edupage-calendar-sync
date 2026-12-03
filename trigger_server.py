#!/usr/bin/env python3
"""
A tiny local HTTP server that runs edupage_to_ics.py on demand — meant to
be triggered from an iPhone Shortcut over your home WiFi, so you don't
have to wait for the scheduled cron/Task Scheduler run.

It listens on your local network (not the public internet) and does
nothing until you (or the Shortcut) hit it. A shared secret
(TRIGGER_SECRET) is required, so other devices on the same WiFi can't
trigger it.

Run it:
    python3 trigger_server.py

Leave it running in a terminal, or set it up to start automatically at
login (see README.md's "On-demand trigger" section).
"""

import hmac
import os
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = int(os.environ.get("TRIGGER_PORT", "5005"))
try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass

# Required shared secret so other devices on your WiFi can't trigger it.
# Set TRIGGER_SECRET in your .env; the Shortcut then calls
# http://your-computer.local:5005/sync?secret=...
SECRET = os.environ.get("TRIGGER_SECRET")

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
SCRIPT_PATH = os.path.join(SCRIPT_DIR, "edupage_to_ics.py")


class Handler(BaseHTTPRequestHandler):
    def _unauthorized(self):
        self.send_response(401)
        self.end_headers()
        self.wfile.write(b"missing or wrong secret")

    def do_GET(self):
        if self.path.split("?")[0] not in ("/sync", "/"):
            self.send_response(404)
            self.end_headers()
            return

        query = self.path.split("?", 1)[1] if "?" in self.path else ""
        params = dict(p.split("=", 1) for p in query.split("&") if "=" in p)
        if not hmac.compare_digest(params.get("secret", ""), SECRET):
            self._unauthorized()
            return

        result = subprocess.run(
            [sys.executable, SCRIPT_PATH],
            cwd=SCRIPT_DIR,
            capture_output=True,
            text=True,
        )
        ok = result.returncode == 0
        self.send_response(200 if ok else 500)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.end_headers()
        body = result.stdout + result.stderr
        self.wfile.write(body.encode("utf-8"))

    def log_message(self, format, *args):
        # Quieter console output; comment this out if you want full logs.
        pass


if __name__ == "__main__":
    if not SECRET:
        print(
            "ERROR: set TRIGGER_SECRET in your .env first (any long random "
            "string), so other devices on your network can't trigger syncs.",
            file=sys.stderr,
        )
        sys.exit(1)
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    print(f"Listening on http://0.0.0.0:{PORT}/sync — Ctrl+C to stop.")
    print("Find your computer's local address in the README to build the")
    print(f"iPhone Shortcut URL, e.g. http://your-mac-name.local:{PORT}/sync?secret=...")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
