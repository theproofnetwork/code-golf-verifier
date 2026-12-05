"""Run one case in the executor's untrusted sandbox and capture its stdout."""

import base64
import json
import os
from pathlib import Path
import select
import signal
import subprocess
import sys
import tempfile
import time
import traceback

from rules import CASE_SECONDS, MAX_CAPTURE_BYTES, MAX_IO_BYTES

IN = Path("/in")
OUT = Path("/out")


def capture(process, deadline):
    stdout = bytearray()
    while len(stdout) < MAX_CAPTURE_BYTES:
        ready, _, _ = select.select([process.stdout], [], [], max(0, deadline - time.monotonic()))
        if not ready:
            raise subprocess.TimeoutExpired(process.args, CASE_SECONDS)
        chunk = os.read(process.stdout.fileno(), MAX_CAPTURE_BYTES - len(stdout))
        if not chunk:
            break
        stdout.extend(chunk)
    return stdout


def run_case():
    item = json.loads((IN / "item.json").read_text(encoding="utf-8"))
    data = base64.b64decode(item["value"], validate=True)
    with tempfile.TemporaryFile() as stdin:
        stdin.write(data)
        stdin.seek(0)
        command = [sys.executable, "-I", "-S", "-B", "-X", "utf8", str(IN / "prepare.source")]
        with subprocess.Popen(command, cwd="/tmp", stdin=stdin, stdout=subprocess.PIPE,
                              start_new_session=True) as process:
            deadline = time.monotonic() + CASE_SECONDS
            try:
                stdout = capture(process, deadline)
                if len(stdout) > MAX_IO_BYTES:
                    print("The program exceeded the output limit.", file=sys.stderr)
                    return 1
                if process.wait(timeout=max(0, deadline - time.monotonic())) != 0:
                    print(f"The program exited with status {process.returncode}.", file=sys.stderr)
                    return 1
            except subprocess.TimeoutExpired:
                print("The program exceeded the time limit.", file=sys.stderr)
                return 1
            finally:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
    with (OUT / "stdout").open("xb") as result:
        result.write(stdout)
    return 0


if __name__ == "__main__":
    try:
        status = run_case()
    except Exception:
        # An infrastructure error is not evidence against the submission.
        traceback.print_exc()
        status = 126
    sys.exit(status)
