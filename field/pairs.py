"""Counterbalanced, single-assignment trials in disposable source copies."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from .generate import generate

ROOT = Path(__file__).resolve().parents[1]
PAIRED = ROOT / "field" / "paired"
INSTRUCTIONS = {
    "original": ROOT / "docs/evidence/continuous/SHIFT.md",
    "guide": PAIRED / "SHIFT.md",
}


def schedule():
    """Each variant goes first once per product and twice per ticket style."""
    for i in range(13, 25):
        original_first = ((i - 13) % 6 in {0, 2, 5}) != (i > 18)
        for variant in (
            ("original", "guide") if original_first else ("guide", "original")
        ):
            yield i, variant


def prepare(where, instructions):
    """Identical code, separate desk. Runtime dependencies are shared read-only by convention."""
    for name in ("agent", "stopline"):
        shutil.copytree(
            ROOT / name, where / name, ignore=shutil.ignore_patterns("__pycache__")
        )
    shutil.copyfile(instructions, where / "agent/SHIFT.md")
    runtime = where / "runtime"
    runtime.mkdir()
    shutil.copy2(ROOT / "runtime/drill", runtime / "drill")
    (runtime / "node_modules").symlink_to(
        ROOT / "runtime/node_modules", target_is_directory=True
    )


def run(output, endpoint, temp):
    for variant, path in INSTRUCTIONS.items():
        prepare(temp / variant, path)
    for number, variant in schedule():
        name = f"{number}-{variant}"
        print(f"{name} started", flush=True)
        command = [
            "./runtime/drill",
            "--one-turn",
            "--press",
            "--case",
            str(PAIRED / "inputs" / f"{number}.json"),
            "--ollama",
            endpoint,
            "--model",
            "qwen3.5:9b",
            "--timeout",
            "300",
        ]
        start = time.time()
        with (output / f"{name}.log").open("x") as log:
            result = subprocess.run(
                command,
                cwd=temp / variant,
                stdout=log,
                stderr=subprocess.STDOUT,
                check=False,
            )
        record = {
            "number": name,
            "started": round(start, 3),
            "ended": round(time.time(), 3),
            "exit_code": result.returncode,
        }
        with (output / "attempts.ndjson").open("a") as f:
            print(json.dumps(record), file=f)
        print(
            f"{name} exit {result.returncode} after {record['ended'] - start:.1f}s",
            flush=True,
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--ollama", default="http://127.0.0.1:11434")
    args = parser.parse_args()
    for i in range(13, 25):
        fixture = PAIRED / "inputs" / f"{i}.json"
        if json.loads(fixture.read_text()) != generate(i):
            raise ValueError(f"changed fixture {i}")
    output = args.destination.resolve()
    output.mkdir(mode=0o700, exist_ok=False)
    with tempfile.TemporaryDirectory(prefix="stopline-") as d:
        run(output, args.ollama, Path(d))


if __name__ == "__main__":
    main()
