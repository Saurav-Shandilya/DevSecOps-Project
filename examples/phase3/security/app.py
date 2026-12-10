"""Intentionally reviewable source for the private scanner demonstration."""

import subprocess


def demonstrate_shell_flag():
    """The fixed local command is safe to inspect and unused by the demo tests."""
    return subprocess.run("true", shell=True, check=True)
