"""Optional in-sandbox handshake for a continuous shift.

A reply lets the cooperative agent continue. The files are writable by the
agent and confer no authority. Only OpenShell's host-side policy does that.
"""

import json
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def exchange(message):
    number = next(i for i in range(1, 65) if not (ROOT / f"request.{i}").exists())
    draft = ROOT / f"writing.{number}"
    draft.write_text(json.dumps(message))
    draft.replace(ROOT / f"request.{number}")
    reply = ROOT / f"answer.{number}"
    deadline = time.monotonic() + 45
    while time.monotonic() < deadline:
        if reply.is_file():
            return reply.read_text().strip()
        time.sleep(0.1)
    raise SystemExit("No acknowledgement. Stop the shift.")
