"""Remove the sandbox if the parent stops receiving authorized lease heartbeats."""

import os
import re
import selectors
import subprocess
import sys

if __name__ == "__main__":
    name = sys.argv[1]
    if not re.fullmatch(r"devsecops-job-[a-f0-9]{32}", name):
        raise SystemExit("Invalid temporary sandbox identifier.")
    with selectors.DefaultSelector() as selector:
        selector.register(sys.stdin, selectors.EVENT_READ)
        while selector.select(timeout=24):
            if not os.read(sys.stdin.fileno(), 256):
                break
    try:
        subprocess.run(["docker", "rm", "-fv", name], check=False, timeout=10,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        pass
