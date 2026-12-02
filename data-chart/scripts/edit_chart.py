#!/usr/bin/env python3
"""edit_chart.py -- change the mapping, not the pixels.

    python3 edit_chart.py --spec /app/output/source/chart_spec.json \
        --set 'chart.y.labels=["Control","LPS+"]' --out /app/output --input /input

Patches go to the chart spec (the only source of truth), are logged with
before/after and a new revision, and the whole export set is regenerated --
including re-running the read-back check on the new SVG.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def coerce(v):
    v = v.strip()
    try:
        return json.loads(v)
    except Exception:
        return v


def patch(spec, expr):
    if "=" not in expr:
        raise SystemExit(f"patch must be key=value: {expr!r}")
    key, val = expr.split("=", 1)
    val = coerce(val)
    parts = [p for p in key.split(".") if p]
    node = spec
    for p in parts[:-1]:
        if p not in node or not isinstance(node[p], dict):
            node[p] = {}
        node = node[p]
    old = node.get(parts[-1])
    node[parts[-1]] = val
    return {"target": key, "before": old, "after": val}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", required=True)
    ap.add_argument("--set", dest="sets", action="append", default=[])
    ap.add_argument("--data", default=None, help="replace the source table path")
    ap.add_argument("--size", default=None, help="WxH in mm, e.g. 180x80")
    ap.add_argument("--out", required=True)
    ap.add_argument("--input", default=None)
    ap.add_argument("--note", default="")
    args = ap.parse_args(argv)

    spec = json.load(open(args.spec, encoding="utf-8"))
    changes = [patch(spec, s) for s in args.sets]
    if args.data:
        changes.append(patch(spec, f"chart.data.path={json.dumps(args.data)}"))
    if args.size:
        w, _, h = args.size.lower().partition("x")
        changes.append(patch(spec, f"chart.size_mm={json.dumps([float(w), float(h)])}"))
    if not changes:
        print(json.dumps({"status": "no-op"}))
        return 1

    spec["revision"] = int(spec.get("revision", 1)) + 1
    json.dump(spec, open(args.spec, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    logp = os.path.join(args.out, "source", "change_log.json")
    log = []
    if os.path.exists(logp):
        try:
            log = json.load(open(logp, encoding="utf-8"))
        except Exception:
            log = []
    log.append({"revision": spec["revision"], "action": "edit", "note": args.note,
                "changes": changes, "spec": os.path.basename(args.spec)})
    os.makedirs(os.path.dirname(logp), exist_ok=True)
    json.dump(log, open(logp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    cmd = [sys.executable, os.path.join(HERE, "run_chart.py"),
           "--out", args.out, "--spec", args.spec]
    if args.input:
        cmd += ["--input", args.input]
    print(json.dumps({"status": "rerender", "revision": spec["revision"],
                      "changes": changes}, ensure_ascii=False))
    return subprocess.call(cmd)


if __name__ == "__main__":
    sys.exit(main())
