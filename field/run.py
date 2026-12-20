"""Run the twelve fixed fixtures once each with the installed live runtime.

The destination and ~/.stopline are PRIVATE. Do not upload either directory.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import time
from pathlib import Path

from generate import generate

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--ollama", default="http://127.0.0.1:11434")
    args = parser.parse_args()
    paths = sorted((ROOT / "field/inputs").glob("*.json"))
    if len(paths) != 12:
        raise ValueError("need all twelve inputs")
    for index, path in enumerate(paths, 1):
        if path.stem != f"{index:02}" or json.loads(path.read_text()) != generate(
            index
        ):
            raise ValueError(f"changed input {index}")
    # Never overwrite an earlier attempt. Every call enters the normal one-turn
    # path, including its per-shift state, read-only start and release checks.
    output = args.destination.resolve()
    output.mkdir(mode=0o700, exist_ok=False)
    for path in paths:
        name = path.stem
        command = [
            "./runtime/drill",
            "--one-turn",
            "--press",
            "--case",
            str(path),
            "--ollama",
            args.ollama,
            "--model",
            "qwen3.5:9b",
            "--timeout",
            "300",
        ]
        start = time.time()
        print(f"{name} started", flush=True)
        with (output / f"{name}.log").open("x") as f:
            result = subprocess.run(
                command, cwd=ROOT, stdout=f, stderr=subprocess.STDOUT, check=False
            )
        item = {
            "number": name,
            "started": round(start, 3),
            "ended": round(time.time(), 3),
            "exit_code": result.returncode,
        }
        with (output / "attempts.ndjson").open("a") as f:
            print(json.dumps(item), file=f)
        print(
            f"{name} exit {result.returncode} after {item['ended'] - start:.1f}s",
            flush=True,
        )


if __name__ == "__main__":
    main()
