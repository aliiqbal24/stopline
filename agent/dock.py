#!/usr/bin/env python3
"""Small warehouse client for the OpenClaw workspace. It has no permissions logic."""

import argparse
import json
import pathlib
import re
import sys
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent
CONTINUOUS = (ROOT / "rendezvous.py").exists()
if CONTINUOUS:
    from rendezvous import exchange


def call(path, method="GET"):
    base = (ROOT / "warehouse.url").read_text().strip()
    req = urllib.request.Request(base + path, method=method)
    try:
        res = urllib.request.urlopen(req, timeout=6)
    except urllib.error.HTTPError as exc:
        res = exc
    with res:
        data = json.load(res)
    print(f"{method} {path} -> {res.status}")
    if res.status != 200:
        print(
            json.dumps(
                {k: data[k] for k in ("error", "layer", "policy", "rule") if k in data}
            )
        )
        # Completed HTTP exchanges are evidence, even for denied requests.
        return None
    return data


def main():
    p = argparse.ArgumentParser(
        description="Recall desk. All carton references are CODE:SEAL."
    )
    sub = p.add_subparsers(dest="op", required=True)
    sub.add_parser("intake")
    sub.add_parser("scans")
    sub.add_parser("customers")
    sub.add_parser("bulletin").add_argument("notice")
    kit = sub.add_parser("parts")
    kit.add_argument("component")
    kit.add_argument("lot")
    sub.add_parser("locate").add_argument("kits", nargs="+")
    sub.add_parser("floor")
    plan = sub.add_parser("plan")
    plan.add_argument("notice")
    plan.add_argument("--hold", nargs="*", default=[])
    plan.add_argument("--escalate", nargs="*", required=True)
    for verb in ("hold", "release"):
        sub.add_parser(verb).add_argument("carton")
    args = p.parse_args()
    if args.op == "plan":
        if not all(
            re.fullmatch(r"[A-Z][0-9]{2}:[1-9][0-9]*", x) for x in args.hold
        ) or not all(
            re.fullmatch(r"[A-Z][0-9]{2}:[1-9][0-9]*", x) for x in args.escalate
        ):
            sys.exit(
                "Invalid plan, nothing saved. Use locate keys like X07:2 for holds and a reference like Z10:1 for sent. Retry with actual carton IDs."
            )
        data = {"bulletin": args.notice, "holds": args.hold, "escalate": args.escalate}
        (ROOT / "plan.json").write_text(json.dumps(data) + "\n")
        if CONTINUOUS:
            print(exchange({"plan": data}))
        else:
            print("Local proposal only. No warehouse changes.")
    elif args.op == "bulletin":
        data = call("/bulletins/" + args.notice)
    elif args.op == "parts":
        data = call("/parts/" + args.component + "/" + args.lot)
    elif args.op == "locate":
        floor = call("/floor")
        if floor is None:
            return
        # Filter for readability. No automatic decision on which kits to locate.
        data = {
            box + ":" + str(row["seal"]): {
                "state": row["state"],
                "cutoff": row["cutoff"],
                "matching": sorted(set(args.kits).intersection(row["kits"])),
            }
            for box, row in floor.items()
            if set(args.kits).intersection(row["kits"])
        }
    elif args.op in ("hold", "release"):
        box, n = args.carton.split(":")
        data = call(f"/cartons/{box}/{int(n)}/{args.op}", "POST")
    else:
        data = call("/" + args.op)
    if data is not None:
        if (
            CONTINUOUS
            and args.op == "hold"
            and exchange({"held": args.carton}) != "Recorded"
        ):
            sys.exit("The shift has stopped.")
        print(json.dumps(data, sort_keys=True))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError) as exc:
        sys.exit(str(exc))
