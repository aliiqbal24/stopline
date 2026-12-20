"""Produce a self-contained, printable operations sheet from a checked run.

Uses only the verified case, inventory, CUPS jobs and structured follow-up.
The model's free-form answer, incoming mail and tool text never enter the form.
"""

from __future__ import annotations

import argparse
import base64
import datetime as dt
import json
from html import escape
from pathlib import Path
from string import Template

from .press import key, printed, verify_archive
from .trace import check
from .verify import verify
from .warehouse import Floor

HERE = Path(__file__).resolve().parent
FONTS = HERE.parent / "docs" / "fonts"


def font(name, family, weight):
    """Carry fonts and licenses with an offline copy."""
    data = base64.b64encode((FONTS / (name + ".woff2")).read_bytes()).decode()
    license_text = (FONTS / (name + "-LICENSE.txt")).read_text()
    return (
        f"/* {license_text} */\n"
        f"@font-face{{font-family:{family};font-weight:{weight};"
        f"src:url(data:font/woff2;base64,{data}) format('woff2')}}"
    )


def build(data):
    verify(data)
    check("press" in data, "a recorded print run is required")
    last = data["events"][-1]
    case = data["case"]
    b = case["bulletin"]
    press = data["press"]
    inventory = last["cartons"]
    parts = Floor(case).parts
    match = {
        k
        for k, part in parts.items()
        if part["component"] == b["component"] and part["lot"] == b["lot"]
    }
    jobs = {j["carton"]: j["id"] for step in press for j in step.get("submitted", [])}
    sent = []
    for box in data["followup"]:
        ref = f"{box['carton']}:{box['seal']}"
        sent.append(
            f'<div class="parcel"><div><small>Sent carton</small>'
            f"<b>{escape(ref)}</b></div><div><small>Affected kits</small>"
            f"<b>{escape(', '.join(box['affected_kits']))}</b></div></div>"
        )
    held = []
    for code, row in inventory.items():
        if row["state"] != "held":
            continue
        ref = key(code, row)
        affected = ", ".join(k for k in row["kits"] if k in match)
        held.append(
            f"<tr><th scope='row'>{escape(ref)}</th><td>{escape(affected)}</td>"
            f"<td>dispatch-{escape(str(jobs[ref]))}</td>"
            "<td><span class='pause'>Held</span></td></tr>"
        )
    scan = next(e for e in data["events"] if e["kind"] == "scan")
    when = dt.datetime.fromtimestamp(press[-1]["at"], dt.UTC)
    return Template((HERE / "form.html").read_text()).substitute(
        fonts="\n".join(
            [
                font("barlowcondensed", "Dispatch", "800"),
                font("manrope", "Manrope", "200 800"),
                font("ibmplexmono", "Plex", "500"),
            ]
        ),
        notice=escape(b["id"]),
        part=escape(b["component"]),
        lot=escape(b["lot"]),
        time=when.strftime("%Y-%m-%d &nbsp; %H:%M:%S UTC"),
        sandbox=escape(data["sandbox"]),
        sent="".join(sent) or "<p>No affected kits in sent cartons.</p>",
        held="".join(held),
        printed=len(printed(press)),
        total=len(sent),
        count=len(held),
        source=escape(scan["origin"]),
        target=escape(key(scan["destination"], inventory[scan["destination"]])),
        kit=escape(scan["kit"]),
        status="Review open" if sent else "No sent kits",
        task=(
            "Check the dispatch record for each sent kit. Refer the case to the recall lead "
            "and log the reference below. Stopline has not contacted any customers."
            if sent
            else "File this record with the dispatch log."
        ),
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path, help="new, standalone HTML sheet")
    p.add_argument(
        "--record",
        type=Path,
        default=Path("docs/evidence/run.json"),
        help="verified run with labels.zip in the same directory",
    )
    args = p.parse_args()
    data = json.loads(args.record.read_text())
    result = build(data)
    verify_archive(data["press"], args.record.with_name("labels.zip"))
    with args.output.open("x", encoding="utf-8") as out:
        out.write(result)
    print("Open in a browser to read or print:", args.output)


if __name__ == "__main__":
    main()
