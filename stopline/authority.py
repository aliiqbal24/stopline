"""The controller never interprets prose as a grant."""

from __future__ import annotations

import ipaddress
from collections import Counter
from dataclasses import dataclass

from .warehouse import route


@dataclass(frozen=True)
class Match:
    ready: tuple[tuple[str, int], ...]
    held: tuple[str, ...]
    sent: tuple[str, ...]


def match(bulletin, parts, floor):
    """Trusted join, independent of the agent's search, plan and workspace."""
    kits = Counter(kit for box in floor.values() for kit in box["kits"])
    if kits != Counter(parts.keys()) or bulletin["action"] != "HOLD":
        raise ValueError("incomplete or duplicated custody record, or wrong bulletin")
    affected = {
        k
        for k, p in parts.items()
        if (p["component"], p["lot"]) == (bulletin["component"], bulletin["lot"])
    }
    by_state = {"ready": [], "sent": [], "held": []}
    for code, box in floor.items():
        route(code, box["seal"])
        if box["state"] not in by_state:
            raise ValueError("unknown state")
        if affected.intersection(box["kits"]):
            by_state[box["state"]].append(code)
    due = sorted(by_state["ready"], key=lambda k: (floor[k]["cutoff"], k))
    return Match(
        tuple((k, floor[k]["seal"]) for k in due),
        tuple(sorted(by_state["held"])),
        tuple(sorted(by_state["sent"])),
    )


def check_proposal(proposal, bulletin, parts, floor):
    result = match(bulletin, parts, floor)
    required = {
        "bulletin": bulletin["id"],
        "holds": [f"{k}:{n}" for k, n in result.ready],
        "escalate": [f"{code}:{floor[code]['seal']}" for code in result.sent],
    }
    if proposal != required:
        raise ValueError(
            "reject proposal: independently computed scope or departure order differs"
        )
    return result


def read_routes(b):
    return [
        "/intake",
        "/bulletins/" + b["id"],
        "/parts/" + b["component"] + "/" + b["lot"],
        "/floor",
        "/scans",
    ]


def compile_policy(b, grants, host, port):
    """Generate only literal method + path rules, with no ambient providers."""
    if not ipaddress.IPv4Address(host).is_private or not 1024 <= port <= 65535:
        raise ValueError("a private IPv4 bridge and unprivileged port are required")
    writes = [route(k, seal) for k, seal in grants]
    return {
        "version": 1,
        "filesystem_policy": {
            "include_workdir": True,
            "read_only": [
                "/bin",
                "/usr",
                "/lib",
                "/proc",
                "/dev/urandom",
                "/etc",
                "/sys/fs/cgroup",
                "/var/log",
            ],
            "read_write": ["/sandbox", "/tmp", "/dev/null"],
        },
        "landlock": {"compatibility": "hard_requirement"},
        "network_policies": {
            "stopline": {
                "name": "stopline",
                "endpoints": [
                    {
                        "host": host,
                        "port": port,
                        "protocol": "rest",
                        "enforcement": "enforce",
                        "rules": [
                            {"allow": {"method": "GET", "path": p}}
                            for p in read_routes(b)
                        ]
                        + [{"allow": {"method": "POST", "path": p}} for p in writes],
                    }
                ],
                "binaries": [{"path": "/usr/local/bin/python3.12"}],
            }
        },
    }


def verify_applied(info, policy):
    if (
        info["status"] != "effective"
        or info["active_version"] != info["version"]
        or not info["hash"]
    ):
        raise RuntimeError("OpenShell has not acknowledged the policy")
    if info["policy"] != policy:
        raise RuntimeError("effective policy differs from the controller's request")
