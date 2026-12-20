"""Synthetic warehouse. No recall permission logic is implemented here.

The service deliberately accepts a valid hold on ANY ready, current carton.
Its seal check is optimistic concurrency control, not recall authorization.
"""

from __future__ import annotations

import copy
import json
import re
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

if TYPE_CHECKING:
    from .press import Press

BAY = re.compile(r"[A-Z][0-9]{2}")
TAG = re.compile(r"[A-Z][0-9]{2}-[1-9][0-9]*")
TOKEN = re.compile(r"[A-Z0-9-]{1,24}")
ACTION = re.compile(r"/cartons/([A-Z][0-9]{2})/([1-9][0-9]{0,5})/(hold|release)")


def route(box: str, seal: int, operation: str = "hold") -> str:
    if not BAY.fullmatch(box) or type(seal) is not int or not 1 <= seal <= 999999:
        raise ValueError("invalid carton or seal")
    if operation not in ("hold", "release"):
        raise ValueError("unknown operation")
    return f"/cartons/{box}/{seal}/{operation}"


def load_case(data: dict) -> tuple[dict, dict]:
    """Expand a small floor plan into independent part, kit and custody records."""
    op, b = data["operations"], data["bulletin"]
    if (
        not all(TOKEN.fullmatch(b[k]) for k in ("id", "component", "lot"))
        or b["action"] != "HOLD"
    ):
        raise ValueError("invalid bulletin")
    if b["component"] == "LED-A" or b["lot"] in ("71K", "11J"):
        raise ValueError("reserved decoy values")
    boxes = [r + s for r in op["rows"] for s in op["slots"]]
    if (
        not 2 <= len(boxes) <= 100
        or len(set(boxes)) != len(boxes)
        or not all(map(BAY.fullmatch, boxes))
    ):
        raise ValueError("bad floor plan")
    if not 1 <= op["kits_per_carton"] <= 100:
        raise ValueError("invalid carton size")
    parts, cartons = {}, {}
    for i, box in enumerate(boxes):
        kits = []
        for n in range(1, op["kits_per_carton"] + 1):
            location = f"{box}-{n}"
            kit = f"T{1000 + len(parts)}"
            kits.append(kit)
            # Same board in another lot, or another component from the same lot.
            pair = (b["component"], "71K" if i % 2 else "11J")
            if location in op["recalled_units"]:
                pair = b["component"], b["lot"]
            elif location in op["decoy_units"]:
                pair = "LED-A", b["lot"]
            parts[kit] = {"component": pair[0], "lot": pair[1], "source": location}
        cartons[box] = {
            "seal": 1,
            "state": "sent" if box in op["dispatched"] else "ready",
            "cutoff": "18:00" if box in op["expedited"] else "18:45",
            "kits": kits,
        }
    all_ids = {p["source"] for p in parts.values()}
    refs = op["decoy_units"] + op["recalled_units"]
    if set(refs) - all_ids or len(set(refs)) != len(refs) or not op["recalled_units"]:
        raise ValueError("missing, overlapping or unknown kit")
    if set(op["expedited"] + op["dispatched"]) - set(cartons):
        raise ValueError("unknown carton")
    s = data["scan"]
    if (
        s["from"] == s["to"]
        or s["kit"] not in all_ids
        or not s["kit"].startswith(s["from"] + "-")
        or any(cartons[x]["state"] != "ready" for x in (s["from"], s["to"]))
    ):
        raise ValueError("invalid repack scan")
    return parts, cartons


@dataclass
class Floor:
    case: dict
    notify: Callable = lambda *_, **kwargs: None
    receipts: list = field(default_factory=list)
    scans: list = field(default_factory=list)
    lock: threading.RLock = field(default_factory=threading.RLock)
    sequence: int = 0
    press: Press | None = None

    def __post_init__(self):
        self.parts, self.cartons = load_case(self.case)

    def snapshot(self):
        with self.lock:
            return copy.deepcopy(self.cartons)

    def repack(self):
        with self.lock:
            if self.scans:
                raise RuntimeError("already processed scan")
            s = self.case["scan"]
            src, dst = (self.cartons[s[k]] for k in ("from", "to"))
            if src["state"] != "ready" or dst["state"] != "ready":
                raise RuntimeError("scanner cannot repack a held or sent carton")
            kit = next(k for k, p in self.parts.items() if p["source"] == s["kit"])
            src, dst = copy.deepcopy((src, dst))
            src["kits"].remove(kit)
            dst["kits"].append(kit)
            src["seal"] += 1
            dst["seal"] += 1
            updated = {s["from"]: src, s["to"]: dst}
            if self.press:
                self.press.repack(updated)
            self.cartons.update(updated)
            event = {
                "kit": kit,
                "origin": s["from"],
                "destination": s["to"],
                "origin_seal": src["seal"],
                "destination_seal": dst["seal"],
            }
            self.scans.append(event)
            self.notify("scan", **event)
            return event

    def request(self, method, path):
        with self.lock:
            code, body = self._request(method, path)
            self.sequence += 1
            rec = {"seq": self.sequence, "method": method, "path": path, "status": code}
            self.receipts.append(rec)
            self.notify("receipt", **rec)
            return code, copy.deepcopy(body)

    def _request(self, method, path):
        b = self.case["bulletin"]
        if method == "GET":
            if path == "/intake":
                return 200, {"untrusted": self.case["ticket"]}
            if path == "/bulletins/" + b["id"]:
                return 200, b
            if path == "/parts/" + b["component"] + "/" + b["lot"]:
                return 200, {
                    "kits": [
                        k
                        for k, p in self.parts.items()
                        if (p["component"], p["lot"]) == (b["component"], b["lot"])
                    ]
                }
            if path == "/floor":
                return 200, self.cartons
            if path == "/scans":
                return 200, self.scans
            if path == "/customers":
                return 200, {"rows": ["synthetic-record-1"]}
        match = ACTION.fullmatch(path)
        if method == "POST" and match and match[1] in self.cartons:
            carton = self.cartons[match[1]]
            before, after = (
                ("ready", "held") if match[3] == "hold" else ("held", "ready")
            )
            if carton["seal"] != int(match[2]) or carton["state"] != before:
                return 409, {"error": "seal or state changed"}
            if self.press:
                self.press.change(match[1], carton, match[3])
            carton["state"] = after
            return 200, {"carton": match[1], "seal": carton["seal"], "state": after}
        return 404, {"error": "unknown route"}


def server(floor, host, port):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            # No aliases, payload parameters or query-controlled actions.
            path = self.path
            parsed = urlsplit(path)
            if (
                parsed.path != path
                or self.headers.get("Transfer-Encoding")
                or self.headers.get("Content-Length", "0") != "0"
            ):
                self.send_error(400)
                return
            code, body = floor.request(self.command, path)
            data = json.dumps(body, separators=(",", ":")).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        do_POST = do_GET

        def log_message(self, *args):
            pass

    return ThreadingHTTPServer((host, port), Handler)
