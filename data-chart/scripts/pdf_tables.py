#!/usr/bin/env python3
"""pdf_tables.py -- pull candidate data tables out of a PDF text layer.

    python3 pdf_tables.py --pdf paper.pdf --out data/

This does NOT invent numbers: it only rewrites characters that are present in the
PDF text layer, keeping the page number and the original line so every value can be
checked against the page.  Columns are split on runs of 2+ spaces, which is how
`pdftotext -layout` preserves table geometry.  If a block fails to parse as a
rectangular table of numbers, it is reported, not guessed.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import shutil
import subprocess
import sys

NUM = re.compile(r"^[-+]?\d+(?:[.,]\d+)?(?:[eE][-+]?\d+)?%?$")


def page_texts(pdf):
    if not shutil.which("pdftotext"):
        raise SystemExit("pdftotext not available; cannot read the PDF text layer")
    info = subprocess.run(["pdfinfo", pdf], capture_output=True, text=True).stdout
    m = re.search(r"Pages:\s+(\d+)", info)
    n = int(m.group(1)) if m else 1
    out = []
    for i in range(1, n + 1):
        t = subprocess.run(["pdftotext", "-layout", "-f", str(i), "-l", str(i), pdf, "-"],
                           capture_output=True, text=True).stdout
        out.append(t)
    return out


def blocks(text):
    """Contiguous runs of lines that look like table rows (>=3 wide-gap columns)."""
    cur, res = [], []
    for line in text.splitlines():
        cells = [c.strip() for c in re.split(r"\s{2,}", line.strip()) if c.strip()]
        is_row = len(cells) >= 3 and sum(1 for c in cells if NUM.match(c)) >= 2
        if is_row:
            cur.append((line, cells))
        else:
            if len(cur) >= 2:
                res.append(cur)
            cur = []
    if len(cur) >= 2:
        res.append(cur)
    return res


def to_table(rows):
    width = max(len(c) for _, c in rows)
    padded = [c + [""] * (width - len(c)) for _, c in rows]
    headerless = sum(1 for c in padded[0] if NUM.match(c))
    header = [] if headerless >= max(2, len(padded[0]) // 2) else padded[0]
    body = padded[1:] if header else padded
    return header, body


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf", required=True)
    ap.add_argument("--out", default="data")
    args = ap.parse_args(argv)
    os.makedirs(args.out, exist_ok=True)
    report, found = {"pdf": os.path.basename(args.pdf), "tables": [], "notes": []}, 0
    for pno, text in enumerate(page_texts(args.pdf), start=1):
        for k, blk in enumerate(blocks(text), start=1):
            header, body = to_table(blk)
            if len(body) < 2:
                continue
            found += 1
            name = f"{os.path.splitext(os.path.basename(args.pdf))[0]}_p{pno}_t{k}.csv"
            path = os.path.join(args.out, name)
            with open(path, "w", encoding="utf-8", newline="") as fh:
                w = csv.writer(fh)
                if header:
                    w.writerow(header)
                else:
                    w.writerow([f"col{i+1}" for i in range(len(body[0]))])
                w.writerows(body)
            report["tables"].append({"file": name, "page": pno, "rows": len(body),
                                     "cols": len(body[0]),
                                     "has_header": bool(header),
                                     "first_source_line": blk[0][0].strip()[:120]})
    if not found:
        report["notes"].append("no rectangular numeric table found; check whether the page "
                               "is a scanned image (no text layer) or a figure, not a table")
    json.dump(report, open(os.path.join(args.out, "pdf_tables.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print(json.dumps({"tables": found, "report": os.path.join(args.out, "pdf_tables.json")},
                     ensure_ascii=False))
    return 0 if found else 1


if __name__ == "__main__":
    sys.exit(main())
