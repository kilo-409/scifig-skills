#!/usr/bin/env python3
"""Source-preserving edit of a figure spec, then re-render everything.

    python3 edit.py --spec /app/output/source/figure_spec.json \
        --set "entity:E2.label=ARF7 (auxin response factor)" --out /app/output

Every patch is applied to the spec (the single source of truth), recorded in
source/change_log.json with before/after, and the whole export set is regenerated
from it.  Nothing is edited in the bitmap or the SVG by hand.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import scifig_spec as specmod


def coerce(v):
    v = v.strip()
    try:
        return json.loads(v)
    except Exception:
        return v


def apply_patch(spec, patch):
    """patch examples: entity:E2.label=..., relation:R1.type=inhibit,
       group:G1.label=..., canvas.width_mm=85, legend.show=false, title=...
    """
    if "=" not in patch:
        raise ValueError(f"patch needs key=value: {patch!r}")
    key, value = patch.split("=", 1)
    value = coerce(value)
    parts = key.split(".")
    if ":" in parts[0] and len(parts) >= 2:
        coll, ident = parts[0].split(":", 1)
        field = ".".join(parts[1:])
        if coll not in ("entity", "relation", "group", "note"):
            raise ValueError(f"unknown collection {coll!r}")
        cname = {"entity": "entities", "relation": "relations",
                 "group": "groups", "note": "notes"}[coll]
        for item in spec.setdefault(cname, []):
            if str(item.get("id")) == ident:
                old = item.get(field)
                item[field] = value
                return {"target": key, "before": old, "after": value}
        raise ValueError(f"{coll} {ident!r} not found")
    if len(parts) >= 2:
        node = spec
        for p in parts[:-1]:
            node = node.setdefault(p, {})
        old = node.get(parts[-1])
        node[parts[-1]] = value
        return {"target": key, "before": old, "after": value}
    old = spec.get(parts[0])
    spec[parts[0]] = value
    return {"target": key, "before": old, "after": value}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", required=True)
    ap.add_argument("--set", action="append", default=[], dest="patches")
    ap.add_argument("--remove", action="append", default=[],
                    help="entity:E3 / relation:R2")
    ap.add_argument("--add-entity", default=None, help="JSON object")
    ap.add_argument("--add-relation", default=None, help="JSON object")
    ap.add_argument("--data", default=None, help="replacement table for a chart spec")
    ap.add_argument("--out", required=True)
    ap.add_argument("--input", default=None)
    ap.add_argument("--note", default="")
    args = ap.parse_args(argv)

    spec = specmod.load(args.spec)
    changes = []
    for p in args.patches:
        changes.append(apply_patch(spec, p))
    for rm in args.remove:
        coll, _, ident = rm.partition(":")
        cname = {"entity": "entities", "relation": "relations", "group": "groups"}[coll]
        before = [i for i in spec.get(cname, []) if str(i.get("id")) == ident]
        spec[cname] = [i for i in spec.get(cname, []) if str(i.get("id")) != ident]
        changes.append({"target": rm, "before": before, "after": None, "action": "removed"})
    if args.add_entity:
        e = json.loads(args.add_entity)
        spec.setdefault("entities", []).append(e)
        changes.append({"target": f"entity:{e.get('id')}", "before": None, "after": e,
                        "action": "added"})
    if args.add_relation:
        r = json.loads(args.add_relation)
        spec.setdefault("relations", []).append(r)
        changes.append({"target": f"relation:{r.get('id')}", "before": None, "after": r,
                        "action": "added"})
    if args.data:
        spec.setdefault("chart", {})["data"] = args.data
        changes.append({"target": "chart.data", "before": None, "after": args.data,
                        "action": "replaced"})

    if not changes:
        print(json.dumps({"status": "no-op", "reason": "no patch supplied"}))
        return 1

    spec["revision"] = int(spec.get("revision", 1)) + 1
    os.makedirs(os.path.dirname(os.path.abspath(args.spec)) or ".", exist_ok=True)
    with open(args.spec, "w", encoding="utf-8") as fh:
        json.dump(spec, fh, ensure_ascii=False, indent=1)

    logp = os.path.join(args.out, "source", "change_log.json")
    log = []
    if os.path.exists(logp):
        try:
            log = json.load(open(logp, encoding="utf-8"))
        except Exception:
            log = []
    log.append({"revision": spec["revision"], "action": "edit",
                "note": args.note, "changes": changes,
                "spec": os.path.basename(args.spec)})
    os.makedirs(os.path.dirname(logp), exist_ok=True)
    with open(logp, "w", encoding="utf-8") as fh:
        json.dump(log, fh, ensure_ascii=False, indent=1)

    cmd = [sys.executable, os.path.join(HERE, "run.py"), "--out", args.out,
           "--spec", args.spec]
    if args.input:
        cmd += ["--input", args.input]
    print(json.dumps({"status": "rerender", "revision": spec["revision"],
                      "changes": changes}, ensure_ascii=False))
    return subprocess.call(cmd)


if __name__ == "__main__":
    sys.exit(main())
