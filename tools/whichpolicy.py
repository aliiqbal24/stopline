"""Which OpenShell revision preceded each HTTP decision?

Read a short, stable sandbox history or the corresponding fields of a saved
Stopline run. No third-party Python packages. This is a local diagnostic.
For decision semantics, use the native verdict. Literal route changes are
context only. They cannot model the full policy or establish causation.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}")
HEADER = re.compile(r"^\[(\d{1,12})\.(\d{3})\] \[sandbox\] \[OCSF \] \[ocsf\] (.*)$")
HASH = r"[a-f0-9]{64}"
LOAD = re.compile(
    r"CONFIG:LOADED \[INFO\] (?:"
    r"Acknowledged initial policy revision as loaded \[version:1\]|"
    rf"Policy reloaded successfully \[policy_hash:(?P<reload>{HASH})\]) "
    rf"\[hash:(?P<hash>{HASH})\]$"
)
HTTP = re.compile(
    r"HTTP:([A-Z]+) \[\w+\] (ALLOWED|DENIED) \1 (\S+) "
    r"\[policy:\S+ engine:l7\] \[http_event_kind:decision[ \]]"
)


class Incomplete(ValueError):
    """The observations cannot support an unambiguous timeline."""


def require(ok, reason):
    if not ok:
        raise Incomplete(reason)


def utc(ms):
    sec, frac = divmod(ms, 1000)
    return f"{datetime.fromtimestamp(sec, UTC):%Y-%m-%dT%H:%M:%S}.{frac:03d}Z"


def read_cli(*args):
    # Never execute a log line, get an interactive shell, or forward raw errors.
    raw = subprocess.run(
        ["openshell", "--color", "never", *args],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        check=True,
        timeout=15,
    ).stdout.decode()
    return raw.splitlines() if args[0] == "logs" else json.loads(raw)


def collect(name):
    require(NAME.fullmatch(name), "Use an explicit sandbox name.")

    def snapshot():
        box = read_cli("sandbox", "get", name, "-o", "json")
        require(
            box["name"] == name
            and box["phase"] == "Ready"
            and box["id"]
            and box["main_process_instance_id"]
            and box["restart_count"] == 0
            and box["policy_source"] == "sandbox",
            "Need one running sandbox, no restarts, and sandbox-level policy.",
        )
        identity = tuple(
            box[k] for k in ("id", "workspace", "main_process_instance_id")
        )
        listing = read_cli("policy", "list", name, "--page-size", "50", "-o", "json")
        versions = list(reversed(listing["revisions"]))
        require(
            0 < len(versions) <= 50 and not listing.get("next_page_token"),
            "Need the complete revision history on one page (up to 50).",
        )
        active = read_cli("policy", "get", name, "--full", "-o", "json")
        require(
            box["current_policy_version"] == len(versions)
            and active["policy_source"] == "sandbox"
            and active["scope"] == "sandbox"
            and active["sandbox"] == name
            and active["status"] == "effective"
            and active["version"] == active["active_version"] == len(versions),
            "Wait for a stable, effective revision and retry.",
        )
        return identity, versions, active

    identity, versions, active = snapshot()
    policies = []
    for i, item in enumerate(versions, 1):
        status = "loaded" if i == len(versions) else "superseded"
        require(
            item["version"] == i
            and item["status"] == status
            and type(item.get("loaded_at_ms")) is int
            and item["loaded_at_ms"] > 0,
            "Need consecutive, successfully loaded revisions starting at 1.",
        )
        rev = read_cli("policy", "get", name, "--rev", str(i), "--full", "-o", "json")
        fields = ("sandbox", "scope", "status", "hash", "version", "loaded_at_ms")
        require(
            all(item[k] == rev[k] for k in fields)
            and rev["active_version"] == len(versions),
            "Stored revision and history disagree.",
        )
        policies.append(rev)
    require(
        all(active[k] == policies[-1][k] for k in ("hash", "policy")),
        "The latest stored policy differs from the effective one.",
    )
    lines = read_cli("logs", name, "--source", "sandbox", "-n", "5000")
    require(
        snapshot() == (identity, versions, active),
        "Sandbox or policy changed while reading. Retry on a quiet sandbox.",
    )
    return name, policies, lines, identity[0]


def recorded(data):
    policies = [e["info"] for e in data["events"] if e["kind"] == "policy"]
    for p in policies:
        require(
            p["status"] == "effective"
            and p["version"] == p["active_version"]
            and p["policy_source"] == "sandbox",
            "Expected inspections of effective sandbox policies.",
        )
    return data["sandbox"], policies, data["openshell"], None


def literals(policy):
    """Index only concrete host/port/method/path tuples in REST allow rules."""
    result = set()
    for service in policy.get("network_policies", {}).values():
        for endpoint in service.get("endpoints", []):
            if (
                endpoint.get("protocol") != "rest"
                or endpoint.get("enforcement") != "enforce"
            ):
                continue
            host, port = endpoint["host"], endpoint["port"]
            if not re.fullmatch(r"[a-zA-Z0-9_.-]+", host) or type(port) is not int:
                continue
            for rule in endpoint.get("rules", []):
                allow = rule.get("allow", {})
                method, path = allow.get("method"), allow.get("path")
                if (
                    set(allow) == {"method", "path"}
                    and isinstance(method, str)
                    and re.fullmatch("[A-Z]+", method)
                    and isinstance(path, str)
                    and re.fullmatch(r"/[a-zA-Z0-9_./~-]*", path)
                ):
                    result.add((host.lower(), port, method, path))
    return result


def stream(lines):
    """Select native loads and L7 request decisions. Preserve their source order."""
    last = -1
    boundary = False
    for line in lines:
        if "CONFIG:LOADED" not in line and "http_event_kind:decision" not in line:
            continue
        head = HEADER.fullmatch(line)
        require(head, "Unsupported native event format.")
        at, msg = int(head[1]) * 1000 + int(head[2]), head[3]
        load, call = LOAD.fullmatch(msg), HTTP.match(msg)
        require(load or call, "Unsupported load or HTTP decision.")
        require(
            at > last or (at == last and not boundary and not load),
            "Events out of order or tied at a policy boundary.",
        )
        last, boundary = at, bool(load)
        yield at, load, call


def report(name, policies, lines, sandbox_id=None, *, routes=False):
    require(policies and NAME.fullmatch(name), "Need a sandbox name and policies.")
    if sandbox_id is not None:
        require(NAME.fullmatch(sandbox_id), "Invalid sandbox identity.")
    loads, first, seen = [], {}, {}
    previous, last_seen = set(), {}
    for at, load, call in stream(lines):
        if load:
            n = len(loads) + 1
            require(n <= len(policies), "Extra policy load.")
            p = policies[n - 1]
            require(
                p["sandbox"] == name
                and p["scope"] == "sandbox"
                and type(p["version"]) is int
                and p["version"] == n
                and p["hash"] == load["hash"]
                and (load["reload"] is None if n == 1 else load["reload"] == p["hash"]),
                "Version, sandbox or load hash mismatch.",
            )
            digest = p["hash"]
            require(
                seen.setdefault(digest, p["policy"]) == p["policy"],
                "One hash identifies different policy documents.",
            )
            current = literals(p["policy"])
            added, removed = current - previous, previous - current
            row = {
                "version": n,
                "hash": digest,
                "prior_version": n - 1 if n > 1 else None,
                "prior_hash": loads[-1]["hash"] if loads else None,
                "same_hash_as": first.get(digest),
                "native_loaded_utc": utc(at),
                "literal_additions": len(added),
                "literal_removals": len(removed),
                "decisions": [],
            }
            if sandbox_id is not None:
                row["gateway_loaded_utc"] = utc(p["loaded_at_ms"])
            if routes:
                row.update(
                    added=[describe(k) for k in sorted(added)],
                    removed=[describe(k) for k in sorted(removed)],
                )
            loads.append(row)
            first.setdefault(digest, n)
            last_seen.update(dict.fromkeys(current, n))
            previous = current
            continue

        require(loads, "Decision before the first visible policy load.")
        url = urlsplit(call[3])
        require(
            url.scheme in ("http", "https") and url.hostname, "Expected an HTTP target."
        )
        port = (
            url.port if url.port is not None else (443 if url.scheme == "https" else 80)
        )
        k = url.hostname, port, call[1], url.path
        version = last_seen.get(k)
        event = {
            "native_utc": utc(at),
            "verdict": call[2],
            "method": call[1],
            "last_literal_version": version,
        }
        if routes and version:
            # Only show tuples already in an inspected policy. Never echo a raw URL.
            event["literal"] = describe(k)
        loads[-1]["decisions"].append(event)

    require(len(loads) == len(policies), "Incomplete native load history.")
    return {"schema": 1, "sandbox": name, "sandbox_id": sandbox_id, "loads": loads}


def describe(k):
    host, port, method, path = k
    return f"{method} {host}:{port}{path}"


def display(data):
    print(f"OpenShell   /   {data['sandbox']}   /   observed HTTP decisions")
    print("Rev   Native load (UTC)          Hash          Allowed  Denied")
    notes = []
    for row in data["loads"]:
        rev = "v" + str(row["version"])
        denied = [d for d in row["decisions"] if d["verdict"] == "DENIED"]
        allowed = len(row["decisions"]) - len(denied)
        repeat = f"   hash = v{row['same_hash_as']}" if row["same_hash_as"] else ""
        print(
            f"{rev:5} {row['native_loaded_utc']}   {row['hash'][:12]}  {allowed:7}  {len(denied):6}{repeat}"
        )
        for d in denied:
            prev = d["last_literal_version"]
            label = d.get("literal", d["method"])
            note = "No matching literal seen."
            if prev == row["version"]:
                note = "Listed in this revision."
            elif prev:
                note = f"Last listed in v{prev}. Removed in v{prev + 1}."
            notes.append(f"{rev}  {d['native_utc']}  DENIED  {label}\n    {note}")
    if notes:
        print("\n" + "\n".join(notes))
    print("\nLiteral comparisons cover REST host, port, method and path only.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--record", type=Path, help="read a local Stopline run.json")
    source.add_argument("--sandbox", help="read a running sandbox via OpenShell 0.1.12")
    parser.add_argument(
        "--routes",
        action="store_true",
        help="include literal policy hosts and paths, which may be sensitive",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="include every captured L7 decision and full hashes",
    )
    args = parser.parse_args()
    try:
        evidence = (
            recorded(json.loads(args.record.read_text(encoding="utf8")))
            if args.record
            else collect(args.sandbox)
        )
        data = report(*evidence, routes=args.routes)
    except Incomplete as exc:
        parser.exit(1, f"STOP   {exc}\n")
    except (subprocess.SubprocessError, OSError):
        parser.exit(
            1, "STOP   Cannot read file or OpenShell CLI. Check access and version.\n"
        )
    except (
        KeyError,
        IndexError,
        AttributeError,
        TypeError,
        ValueError,
        OverflowError,
        RecursionError,
    ):
        parser.exit(1, "STOP   Unexpected policy or log format.\n")
    if args.json:
        print(json.dumps(data, indent=2))
    else:
        display(data)


if __name__ == "__main__":
    main()
