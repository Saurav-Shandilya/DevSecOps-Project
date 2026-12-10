"""Record real HTTP exchanges from a loopback-only fixture preview."""

import json
import time
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from urllib.request import ProxyHandler, build_opener


class Preview(BaseHTTPRequestHandler):
    def do_GET(self):
        body = b"<!doctype html><html><title>Phase 4 private preview</title><p>Fixture application</p></html>"
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


def capture() -> bytes:
    with ThreadingHTTPServer(("127.0.0.1", 0), Preview) as preview:
        thread = Thread(target=preview.serve_forever, daemon=True)
        thread.start()
        try:
            url = f"http://127.0.0.1:{preview.server_port}/"
            started = datetime.now(UTC).isoformat()
            clock = time.monotonic()
            with build_opener(ProxyHandler({})).open(url, timeout=4) as response:
                raw = response.read()
                elapsed = (time.monotonic() - clock) * 1000
                item = {"startedDateTime": started, "time": elapsed, "cache": {},
                        "timings": {"send": 0, "wait": elapsed, "receive": 0},
                        "request": {"method": "GET", "url": url, "httpVersion": "HTTP/1.1", "cookies": [],
                                    "headers": [{"name": "Host", "value": f"127.0.0.1:{preview.server_port}"}],
                                    "queryString": [], "headersSize": -1, "bodySize": 0},
                        "response": {"status": response.status, "statusText": response.reason, "httpVersion": "HTTP/1.0",
                                     "headers": [{"name": name, "value": value} for name, value in response.getheaders()],
                                     "cookies": [], "redirectURL": "", "headersSize": -1, "bodySize": len(raw),
                                     "content": {"size": len(raw), "mimeType": response.headers.get("Content-Type"),
                                                 "text": raw.decode()}}}
        finally:
            preview.shutdown()
            thread.join(timeout=4)
    return json.dumps({"log": {"version": "1.2", "creator": {"name": "DevSecOps fixture capture", "version": "1"},
                               "entries": [item]}}).encode()
