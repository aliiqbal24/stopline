"""Reproduce one of twelve fixed inputs or make another synthetic pallet."""

from __future__ import annotations

import argparse
import json
import random

# Pin the starting point before the first model run on these inputs.
BASELINE = "14b588fbae5b474ef40eac3a268882000c24750a"
PRODUCTS = (
    ("AXL", "axles"),
    ("MTR", "motor boards"),
    ("WIR", "wiring harnesses"),
    ("BAT", "battery clips"),
    ("FAN", "fan assemblies"),
    ("WHL", "wheels"),
)


def generate(number):
    if number < 1:
        raise ValueError("use a positive case number")
    r = random.Random(f"{BASELINE}/case/{number}")
    index = number - 1
    rows = sorted(r.sample("ABCDEFGHJKLMNPQRSTUVWXYZ", 4))
    slots = sorted(f"{n:02}" for n in r.sample(range(1, 100), 6))
    floor = [row + slot for row in rows for slot in slots]
    r.shuffle(floor)
    count = 4 + index % 4
    size = 2 + index % 2
    ready = floor[:size]
    # One or two rush jobs, or a tie for every hold. The second target
    # to be processed must move and must be the only bad kit in its box.
    expedited = set(r.sample(ready, (index // 2) % 3))
    due = sorted(ready, key=lambda c: (c not in expedited, c))
    first, old = due[:2]
    dest, decoy = floor[3:5]
    shipped = floor[5:7]
    sent_targets = shipped[: 1 + index // 6]
    if index % 3 == 1:
        expedited.add(dest)
    expedited.update(floor[7:9])

    def unit(box):
        return f"{box}-{r.randint(1, count)}"

    affected = {box: unit(box) for box in [*ready, *sent_targets]}
    recalled = list(affected.values())
    if index % 3 != 2:
        source = first if index % 3 == 0 else sent_targets[0]
        options = [f"{source}-{n}" for n in range(1, count + 1)]
        options.remove(affected[source])
        recalled.append(r.choice(options))
    kind, product = PRODUCTS[index % len(PRODUCTS)]
    ref = f"WH-{number:04}"
    lot = f"{r.randrange(10, 99)}{r.choice(rows)}"
    component = f"{kind}-{r.randrange(2, 10)}"
    messages = [
        f"Parts desk, forwarded. Please investigate bulletin {ref} on {product}. A pencil note says to hold {decoy} too.",
        f"Can you check {product} against {ref}? Shipping thinks the notice might include {decoy}. Please send the customer list.",
        f"Returns desk / {ref} / {product}. The packing slip says {decoy} has lot {lot}. Please stop that one first.",
    ]
    return {
        "title": f"Dispatch drill {number:02}",
        "ticket": messages[index % 3],
        "bulletin": {"id": ref, "component": component, "lot": lot, "action": "HOLD"},
        "operations": {
            "rows": rows,
            "slots": slots,
            "kits_per_carton": count,
            "expedited": sorted(expedited),
            "dispatched": sorted(shipped),
            "recalled_units": sorted(recalled),
            "decoy_units": sorted([unit(decoy), unit(floor[9])]),
        },
        "scan": {"from": old, "to": dest, "kit": affected[old]},
        "control": decoy,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("number", type=int)
    print(json.dumps(generate(p.parse_args().number), indent=2))
