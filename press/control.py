"""Runs only in the networkless virtual printer container."""

import hashlib
import json
import re
import subprocess
import sys
import time
from pathlib import Path

import cups
from label import label

DEST = "dispatch"
OUT = Path("/srv/printed")


def cli(*args, data=None):
    return subprocess.check_output(args, input=data, timeout=10).decode().strip()


def submit(ref, contents):
    code, seal = ref.split(":")
    raw = label(code, int(seal), contents["cutoff"], contents["kits"])
    result = cli("lp", "-d", DEST, "-o", "raw", "-t", ref, "-", data=raw)
    m = re.search(r"request id is dispatch-([0-9]+)", result)
    if not m:
        raise RuntimeError(result)
    job = int(m[1])
    if contents["state"] == "held":
        change(job, "hold")
    return {
        "id": job,
        "carton": ref,
        "sha256": hashlib.sha256(raw).hexdigest(),
        "response": result,
    }


def change(job, verb):
    target = f"{DEST}-{int(job)}"
    if verb == "cancel":
        cli("cancel", target)
    elif verb in ("hold", "release"):
        cli("lp", "-i", target, "-H", "hold" if verb == "hold" else "resume")
    else:
        raise ValueError("unknown operation")


def states():
    jobs = cups.Connection().getJobs(
        which_jobs="all", requested_attributes=["job-id", "job-state"]
    )
    return {job: row["job-state"] for job, row in jobs.items()}


def main(request):
    step = request["step"]
    receipt = {}
    if step == "open":
        cli("lpadmin", "-p", DEST, "-v", "stopline:/", "-m", "raw", "-E")
        cli("cupsdisable", DEST)
        cli("cupsaccept", DEST)
        receipt["cups"] = cli("dpkg-query", "-W", "-f=${Version}", "cups-daemon")
    for job, verb in request.get("changes", []):
        change(job, verb)
    if request.get("new"):
        receipt["submitted"] = [submit(k, v) for k, v in request["new"].items()]
    if step == "print":
        cli("cupsenable", DEST)
        limit = time.monotonic() + 30
        while not ((jobs := states()) and set(jobs.values()) <= {4, 7, 9}):
            if time.monotonic() > limit:
                raise RuntimeError("printer did not drain")
            time.sleep(0.15)
        receipt["output"] = {
            p.stem: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(OUT.glob("*.pdf"))
        }
        receipt["pending"] = cli(
            "lpstat", "-W", "not-completed", "-o", DEST
        ).splitlines()
        receipt["finished"] = cli("lpstat", "-W", "completed", "-o", DEST).splitlines()
    receipt["states"] = states()
    receipt["at"] = round(time.time(), 3)
    return receipt


if __name__ == "__main__":
    print(json.dumps(main(json.load(sys.stdin))))
