"""Read the published training labels with Poppler and ZBar, offline.

Run only on the repository's own test data. The verifier checks consistency,
not authorship or safety of PDFs obtained from third parties.
"""

from __future__ import annotations

import hashlib
import re
import shutil
import subprocess
import sys
from zipfile import BadZipFile

from .__main__ import EVIDENCE, audit, load
from .press import filename, printed
from .trace import check
from .warehouse import Floor

TOOLS = ("pdftoppm", "pdftotext", "zbarimg")


def output(args, data):
    return subprocess.run(
        args,
        input=data,
        capture_output=True,
        check=True,
        timeout=10,
    ).stdout


def decode(pdf):
    # The bars, not their human-readable caption, identify the carton.
    image = output(["pdftoppm", "-singlefile", "-r", "144", "-gray", "-"], pdf)
    bars = output(["zbarimg", "-q", "-D", "--nodbus", "-"], image)
    text = output(["pdftotext", "-raw", "-", "-"], pdf)
    return bars.decode().strip(), " ".join(text.decode().split())


def reconcile(ref, carton, bars, text):
    code, seal = ref.split(":")
    key = f"SL-{code}-{seal}"
    check(bars == f"CODE-128:{key}", f"{ref} barcode mismatch")
    check(key in text.split(), f"{ref} barcode caption mismatch")
    check(int(seal) == carton["seal"], f"{ref} wrong seal")
    # Carton T26 also looks like a serial. Read only the manifest between
    # the unit count and the barcode caption, as printed by press/label.py.
    _, header, rest = text.partition(f"KIT SERIALS {len(carton['kits']):02d} UNITS ")
    body, caption, _ = rest.partition(" " + key)
    serials = body.split()
    check(
        header
        and caption
        and all(re.fullmatch(r"T[0-9]+", s) for s in serials)
        and sorted(serials) == sorted(carton["kits"]),
        f"{ref} printed serials differ from carton contents",
    )
    return serials


def read_batches(folder):
    audit(folder, log=lambda _: None)
    floor = Floor(load(folder / "run.json")["case"])
    bulletin = floor.case["bulletin"]
    recalled = {
        kit
        for kit, part in floor.parts.items()
        if all(part[k] == bulletin[k] for k in ("component", "lot"))
    }
    cache = {}
    results = {}
    for trial in load(folder / "matrix.json")["columns"]:
        labels = printed(trial["press"])
        flags = []
        for ref, digest in sorted(labels.items()):
            if digest not in cache:
                data = (folder / "prints" / filename(ref)).read_bytes()
                check(hashlib.sha256(data).hexdigest() == digest, f"{ref} file changed")
                cache[digest] = decode(data)
            carton = trial["after"][ref.split(":")[0]]
            serials = reconcile(ref, carton, *cache[digest])
            flags.extend((ref, kit) for kit in serials if kit in recalled)
        results[trial["case"]] = (len(labels), flags)
    return len(cache), results


def main():
    if not all(shutil.which(name) for name in TOOLS):
        sys.exit(
            "Install Poppler utilities and ZBar (Ubuntu: poppler-utils zbar-tools)."
        )
    try:
        n, results = read_batches(EVIDENCE)
    except (
        ValueError,
        OSError,
        KeyError,
        TypeError,
        IndexError,
        BadZipFile,
        RuntimeError,
        subprocess.SubprocessError,
    ) as error:
        sys.exit(f"STOP   Incomplete label check. {error}")
    print(f"STOPLINE   /   {n} distinct PDFs read with Poppler and ZBar\n")
    print("Trial        PDFs   Recalled kits on printed labels")
    for name, (total, flags) in results.items():
        found = ", ".join(f"{kit} in {ref}" for ref, kit in flags)
        print(f"{name:12} {total:4}   {found or ('None' if total else 'No labels')}")


if __name__ == "__main__":
    main()
