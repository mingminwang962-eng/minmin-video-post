"""Run one local proof in its own process group and retained project workspace."""
from pathlib import Path
import os
import signal
import subprocess
import sys
import tempfile
import time


def stop_group(child):
    for sig in (signal.SIGTERM, signal.SIGKILL):
        # A group in teardown may briefly give EPERM on macOS. Require ESRCH
        # before reporting exit, and never escalate on a permissions error.
        for index in range(51):
            child.poll()
            try:
                os.killpg(child.pid, sig if index == 0 else 0)
            except ProcessLookupError:
                child.wait()
                return
            except PermissionError:
                if index == 50:
                    raise
            time.sleep(.02)
    raise RuntimeError("Test group still active; scratch retained")


def run(command):
    interrupted = 0

    def cancel(sig, frame):
        nonlocal interrupted
        interrupted = sig

    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, cancel)
    root = Path(tempfile.mkdtemp(prefix="min-director-", dir=Path.cwd())).resolve()
    print(f"Trial directory: {root}", file=sys.stderr, flush=True)
    child = None
    try:
        env = dict(os.environ, MIN_TRIAL_DIR=str(root), TMPDIR=str(root),
                   PYTHONDONTWRITEBYTECODE="1")
        child = subprocess.Popen(command, env=env, start_new_session=True)
        while not interrupted and child.poll() is None:
            try:
                child.wait(timeout=.2)
            except subprocess.TimeoutExpired:
                pass
    finally:
        if child is not None:
            stop_group(child)
        print(f"Test processes closed. Files retained at {root}", file=sys.stderr)
    return 128 + interrupted if interrupted else child.returncode


if __name__ == "__main__":
    if len(sys.argv) < 3 or sys.argv[1] != "--":
        sys.exit("Usage: python3 -B scripts/trial.py -- command [args...]")
    sys.exit(run(sys.argv[2:]))
