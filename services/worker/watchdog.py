"""Remove the sandbox if the parent stops receiving authorized lease heartbeats."""

import os
import queue
import re
import subprocess
import sys
from threading import Thread


def _pump_stdin(chunks: queue.Queue[bytes]) -> None:
    try:
        fd = sys.stdin.fileno()
        while True:
            data = os.read(fd, 256)
            chunks.put(data)
            if not data:
                break
    except OSError:
        chunks.put(b"")


if __name__ == "__main__":
    name = sys.argv[1]
    if not re.fullmatch(r"devsecops-job-[a-f0-9]{32}", name):
        raise SystemExit("Invalid temporary sandbox identifier.")
    chunks: queue.Queue[bytes] = queue.Queue()
    Thread(target=_pump_stdin, args=(chunks,), daemon=True).start()
    while True:
        try:
            if not chunks.get(timeout=24):
                break
        except queue.Empty:
            break
    try:
        subprocess.run(["docker", "rm", "-fv", name], check=False, timeout=10,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        pass
