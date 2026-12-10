"""Analyze recorded functional traffic inside the network-disabled ZAP job."""

import json
import os
import secrets
import subprocess
import time
from contextlib import suppress
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import ProxyHandler, Request, build_opener

HAR = "/workspace/.devsecops-passive.har"
PORT = 18081
BASE = f"http://127.0.0.1:{PORT}"
KEY = secrets.token_hex(32)
client = build_opener(ProxyHandler({}))


def request(endpoint: str, values=None, *, limit=1_450_000):
    query = urlencode(values or {})
    path = BASE + endpoint + ("?" + query if query else "")
    with client.open(Request(path, headers={"X-ZAP-API-Key": KEY}), timeout=5) as response:
        raw = response.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("ZAP report exceeds the size limit")
    return json.loads(raw)


def run():
    deadline = time.monotonic() + 100
    options = {**os.environ, "HOME": "/tmp", "JAVA_OPTS": "-Xms64m -Xmx512m"}
    process = subprocess.Popen([
        "/zap/zap.sh", "-daemon", "-silent", "-host", "127.0.0.1", "-port", str(PORT), "-dir", "/tmp/zap",
        "-config", "api.key=" + KEY, "-config", "mode=safe", "-config", "autoupdate.checkOnStart=false",
    ], env=options, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        version = None
        while time.monotonic() < deadline and process.poll() is None:
            try:
                version = request("/JSON/core/view/version/")["version"]
                break
            except (URLError, KeyError, OSError):
                time.sleep(.5)
        if not version:
            raise ValueError("ZAP did not become ready")
        message = request("/JSON/exim/action/importHar/",
                          {"filePath": HAR, "sendRequests": "false", "maxMessages": 100})
        if not isinstance(message, dict) or message.get("Result") != "OK":
            raise ValueError("ZAP did not accept recorded traffic")
        messages = request("/JSON/core/view/numberOfMessages/")
        if int(messages.get("numberOfMessages", 0)) <= 0:
            raise ValueError("ZAP did not load any recorded messages")
        while time.monotonic() < deadline:
            if int(request("/JSON/pscan/view/recordsToScan/")["recordsToScan"]) == 0:
                print(json.dumps({"version": version, "report": request("/OTHER/core/other/jsonreport/")}))
                return
            time.sleep(.35)
        raise ValueError("Passive scan did not finish")
    finally:
        if process.poll() is None:
            process.terminate()
            with suppress(subprocess.TimeoutExpired):
                process.wait(timeout=4)
            if process.poll() is None:
                process.kill()


if __name__ == "__main__":
    try:
        run()
    except (ValueError, URLError, OSError, KeyError):
        raise SystemExit("Passive assessment failed.") from None
