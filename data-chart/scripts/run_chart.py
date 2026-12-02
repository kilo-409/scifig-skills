#!/usr/bin/env python3
"""run_chart.py -- source table to editable, verified chart.

    python3 run_chart.py --input /input --out /app/output
    python3 run_chart.py --input /input --out /app/output --spec /app/output/source/chart_spec.json
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

import chartchecks as ck
import chartlib as cl


def find_first(d, names):
    for n in names:
        p = os.path.join(d, n)
        if os.path.exists(p):
            return p
    return None


def collect_text(in_dir):
    """Text of materials, used only to sanity-check category spelling."""
    out = []
    for root, _, files in os.walk(in_dir):
        for f in files:
            p = os.path.join(root, f)
            if f.lower().endswith((".md", ".txt")):
                try:
                    out.append(open(p, encoding="utf-8", errors="replace").read())
                except Exception:
                    pass
            elif f.lower().endswith(".pdf") and __import__("shutil").which("pdftotext"):
                import subprocess
                r = subprocess.run(["pdftotext", "-layout", p, "-"], capture_output=True,
                                   text=True, timeout=120)
                out.append(r.stdout)
    return "\n".join(out)


def template(brief, in_dir):
    data = brief["data_files"][0] if brief["data_files"] else "data.csv"
    cols = []
    try:
        df, info = cl.load_table(os.path.join(in_dir, data))
        cols = info["columns"]
    except Exception:
        pass
    num = cols[1:] if len(cols) > 1 else cols
    return {
        "case_id": brief["case_id"],
        "figure_id": "figure",
        "kind": "chart",
        "chart": {
            "type": "bar",
            "data": {"path": data, "sheet": None},
            "x": {"column": cols[0] if cols else "<category column>", "label": ""},
            "y": {"columns": num[:2], "labels": num[:2], "label": "", "unit": None},
            "error": {"columns": {}, "semantics": None, "n": None},
            "legend": {"show": True, "position": "best"},
            "style": "default",
            "size_mm": [89, 66],
        },
    }


def build_brief(in_dir, case_path, task_path):
    files = []
    for root, dirs, names in os.walk(in_dir):
        dirs[:] = [d for d in dirs if d not in ("out", "output", "__pycache__", ".git")]
        for n in names:
            files.append(os.path.relpath(os.path.join(root, n), in_dir))
    data_files = [f for f in files if os.path.splitext(f)[1].lower()
                  in (".csv", ".tsv", ".xlsx", ".xls", ".json")]
    case = {}
    if case_path and os.path.exists(case_path):
        try:
            case = json.load(open(case_path, encoding="utf-8"))
        except Exception as exc:
            case = {"_error": str(exc)}
    task = open(task_path, encoding="utf-8", errors="replace").read() if task_path and \
        os.path.exists(task_path) else ""
    cid = case.get("case_id") or case.get("id")
    if not cid:
        m = re.search(r"case[_ ]?id[\"':\s]+([\w\-.]+)", task)
        cid = m.group(1) if m else os.path.basename(os.path.abspath(in_dir)) or "case"
    return {"case_id": str(cid), "files": files, "data_files": data_files,
            "case_raw": case, "task_md": task,
            "output_contract": case.get("output_contract") or case.get("outputs") or {},
            "constraints": parse_constraints(task + "\n" + json.dumps(case, ensure_ascii=False))}


def parse_constraints(text):
    c = {}
    m = re.search(r"(\d{2,4})\s*dpi", text, re.I)
    if m:
        c["dpi"] = int(m.group(1))
    m = re.search(r"(\d{2,3}(?:\.\d)?)\s*mm", text)
    if m:
        c["width_mm"] = float(m.group(1))
    fmts = sorted({f.lower() for f in re.findall(r"\b(SVG|PDF|EPS|TIFF|TIF|PNG)\b", text, re.I)})
    if fmts:
        c["formats"] = fmts
    return c


def contract_fill(oc, ctx):
    out, unmapped = {}, []
    fields = list(oc.keys()) if isinstance(oc, dict) else \
        [f if isinstance(f, str) else f.get("name") for f in (oc or [])]
    for f in [x for x in fields if x]:
        low = f.lower()
        v = None
        if "case" in low and "id" in low:
            v = ctx["case_id"]
        elif "status" in low or "outcome" in low:
            v = ctx["status"]
        elif "svg" in low or "edit" in low or "source" in low:
            v = ctx["artifacts"].get("svg")
        elif "pdf" in low:
            v = ctx["artifacts"].get("pdf")
        elif "png" in low or "preview" in low or "render" in low:
            v = ctx["artifacts"].get("png")
        elif "tif" in low:
            v = ctx["artifacts"].get("tiff")
        elif "mark" in low or "mapping" in low or "data" in low:
            v = ctx["mapping"]
        elif "check" in low or "complian" in low or "export" in low:
            v = ctx["checks"]
        elif "evidence" in low or "source" in low or "provenance" in low:
            v = ctx["evidence"]
        elif "uncertain" in low or "limit" in low or "note" in low:
            v = ctx["uncertainty"]
        elif "change" in low or "revision" in low:
            v = ctx["change_log"]
        if v is None:
            unmapped.append(f)
            out[f] = None
        else:
            out[f] = v
    return out, unmapped


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--spec", default=None)
    ap.add_argument("--case", default=None)
    ap.add_argument("--task", default=None)
    ap.add_argument("--formats", default=None)
    ap.add_argument("--dpi", type=int, default=None)
    args = ap.parse_args(argv)

    in_dir = os.path.abspath(args.input)
    if not os.path.isdir(in_dir):
        in_dir = next((p for p in ("/app/input", "/input", os.getcwd()) if os.path.isdir(p)),
                      os.getcwd())
    out_dir = os.path.abspath(args.out)
    for sub in ("figures", "source", "checks", "data"):
        os.makedirs(os.path.join(out_dir, sub), exist_ok=True)

    cfgp = os.path.join(out_dir, "source", "run_config.json")
    cfg = {}
    if os.path.exists(cfgp):
        cfg = json.load(open(cfgp, encoding="utf-8"))
    args.formats = args.formats or cfg.get("formats") or "svg,pdf,png"
    args.dpi = args.dpi or int(cfg.get("dpi") or 600)
    json.dump({"formats": args.formats, "dpi": args.dpi},
              open(cfgp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    formats = [f.strip().lower() for f in args.formats.split(",") if f.strip()]

    case_path = args.case or find_first(in_dir, ("case.json", "input.json", "task.json"))
    task_path = args.task or find_first(in_dir, ("task.md", "TASK.md", "README.md"))
    brief = build_brief(in_dir, case_path, task_path)

    spec_path = args.spec or os.path.join(out_dir, "source", "chart_spec.json")
    if not os.path.exists(spec_path):
        json.dump(template(brief, in_dir),
                  open(os.path.join(out_dir, "source", "chart_spec.template.json"), "w",
                       encoding="utf-8"), ensure_ascii=False, indent=1)
        res = {"case_id": brief["case_id"], "status": "partial",
               "reason": "chart spec not supplied",
               "next_step": "fill source/chart_spec.json from source/chart_spec.template.json "
                            "and rerun with --spec",
               "data_files": brief["data_files"], "constraints": brief["constraints"],
               "limits": ["no chart rendered: mapping spec was not provided"]}
        json.dump(res, open(os.path.join(out_dir, "result.json"), "w", encoding="utf-8"),
                  ensure_ascii=False, indent=1)
        print(json.dumps({"status": "partial", "reason": "no spec"}, ensure_ascii=False))
        return 2

    spec = json.load(open(spec_path, encoding="utf-8"))
    spec["_input_dir"] = in_dir
    spec["_spec_path"] = spec_path
    spec.setdefault("case_id", brief["case_id"])
    canon = os.path.join(out_dir, "source", "chart_spec.json")
    if os.path.abspath(canon) != os.path.abspath(spec_path):
        os.makedirs(os.path.dirname(canon), exist_ok=True)
        json.dump(spec, open(canon, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    fig_id = spec.get("figure_id") or "figure"
    fonts = cl.FontBook(workdir=os.path.join(out_dir, "source", "fonts"))

    errors, warnings = [], []
    built = None
    try:
        built = cl.build(spec, fonts, out_dir)
    except cl.SpecError as exc:
        errors.append(str(exc))
    except Exception as exc:
        errors.append(f"render failed: {exc}")
        traceback.print_exc()

    artifacts, rec, items, mapping = {}, {"rows": []}, [], {}
    if built:
        fig = built["fig"]
        artifacts = cl.export(fig, os.path.join(out_dir, "figures"), fig_id, formats,
                              dpi=args.dpi,
                              meta={"Title": spec.get("title") or fig_id,
                                    "Subject": str(spec.get("case_id"))})
        mapping = {
            "data": built["data"],
            "x": (spec.get("chart") or {}).get("x"),
            "series": built["manifests"][0].get("series_labels") if built["manifests"] else [],
            "y_columns": [c for m in built["manifests"] for c in (m.get("y_columns") or [])],
            "unit": built["manifests"][0].get("unit") if built["manifests"] else None,
            "legend_entries": built["manifests"][0].get("legend") if built["manifests"] else [],
            "axes": [{k: m[k] for k in ("panel", "type", "xlim", "ylim", "xscale", "yscale",
                                        "xlabel", "ylabel", "yticks", "xticks")}
                     for m in built["manifests"]],
        }
        if "svg" in artifacts:
            rec = cl.recover(artifacts["svg"], built["marks"], built["manifests"])
        # sidecars
        write_marks(os.path.join(out_dir, "data", "marks.csv"), rec)
        json.dump(rec, open(os.path.join(out_dir, "data", "svg_verify.json"), "w",
                            encoding="utf-8"), ensure_ascii=False, indent=1)
        json.dump({"marks": built["marks"], "axes": built["manifests"]},
                  open(os.path.join(out_dir, "source", "marks.json"), "w", encoding="utf-8"),
                  ensure_ascii=False, indent=1)

        axes = fig.axes
        items += ck.value_checks(rec)
        items += ck.legend_checks(built["manifests"])
        items += ck.unit_checks(built["manifests"])
        items += ck.range_checks(built["manifests"], built["marks"])
        chart = spec.get("chart") or spec
        items += ck.error_checks(built["manifests"], built["marks"], chart)
        items += ck.missing_checks(built["data"])
        items += ck.entity_name_checks(built["marks"], collect_text(in_dir))
        items += ck.overlap_checks(fig, axes)
        if "svg" in artifacts:
            items += ck.svg_checks(artifacts["svg"], len(built["marks"]))
        expected = []
        for m in built["manifests"]:
            expected += [m.get("ylabel"), m.get("xlabel")]
            expected += [t for _, t in (m.get("yticks") or [])]
            expected += list(m.get("legend") or [])
            expected += list(m.get("categories") or [])[:12]
        expected = [e for e in expected if e]
        if "pdf" in artifacts:
            items += ck.pdf_checks(artifacts["pdf"], expected)
        if "png" in artifacts:
            items += ck.png_checks(artifacts["png"], args.dpi, built["size_mm"])
        for iss in built["issues"]:
            warnings.append(iss)
        plt.close(fig)

    checks_obj = {"overall": ck.overall(items), "dpi": args.dpi, "formats": formats,
                  "items": items}
    json.dump(checks_obj, open(os.path.join(out_dir, "checks", "checks.json"), "w",
                               encoding="utf-8"), ensure_ascii=False, indent=1)

    status = "success"
    limits, uncertainty = [], []
    if errors:
        status = "partial" if artifacts.get("svg") else "failed"
        limits += errors
    if checks_obj["overall"] == "fail":
        status = "partial"
        limits.append("one or more checks failed; see checks/checks.json")
    if not artifacts.get("svg"):
        status = "failed"
        limits.append("no editable vector source produced")
    uncertainty += [{"issue": w, "impact": "a mark or label may not match the source",
                     "action": "inspect data/marks.csv and correct the mapping"} for w in warnings]
    for it in items:
        if it["status"] in ("fail", "warn"):
            uncertainty.append({"issue": f"{it['check']}: {it['detail']}",
                                "impact": "figure may not meet the target requirement",
                                "action": "adjust spec/style and re-run"})

    arts_rel = {k: os.path.relpath(v, out_dir) for k, v in artifacts.items()}
    change_log = [{"revision": spec.get("revision", 1), "action": "created",
                   "detail": f"rendered from {os.path.basename(spec_path)}",
                   "data_sha256": (mapping.get("data") or {}).get("sha256")}]
    if os.path.exists(os.path.join(out_dir, "source", "change_log.json")):
        change_log = json.load(open(os.path.join(out_dir, "source", "change_log.json"),
                                    encoding="utf-8"))

    result = {
        "case_id": spec.get("case_id") or brief["case_id"],
        "status": status,
        "figure_kind": "chart",
        "figure_type": (spec.get("chart") or {}).get("type"),
        "primary_result": {
            "artifacts": arts_rel,
            "size_mm": built["size_mm"] if built else None,
            "marks_total": rec.get("marks_total", 0),
            "marks_matched": rec.get("marks_matched", 0),
            "max_rel_error": rec.get("max_rel_error"),
        },
        "data_mapping": mapping,
        "mark_table": "data/marks.csv",
        "svg_verify": "data/svg_verify.json",
        "evidence": [{"mark_id": r["mark_id"], "series": r["series"], "row": r["row"],
                      "column": r["column"], "value": r["source_value"],
                      "recovered": r.get("recovered"), "status": r["status"]}
                     for r in rec.get("rows", [])][:400],
        "export_checks": checks_obj,
        "sources": [{"path": f, "kind": os.path.splitext(f)[1].lstrip(".").lower()}
                    for f in brief["files"]],
        "uncertainty": uncertainty,
        "change_log": change_log,
        "limits": limits,
        "constraints": brief["constraints"],
        "generated_by": {"tool": "source-value-chart", "version": "1.0.0",
                         "python": sys.version.split()[0],
                         "matplotlib": matplotlib.__version__},
    }
    filled, unmapped = contract_fill(brief.get("output_contract"), {
        "case_id": result["case_id"], "status": status, "artifacts": arts_rel,
        "mapping": mapping, "checks": checks_obj, "evidence": result["evidence"],
        "uncertainty": uncertainty, "change_log": change_log})
    result.update(filled)
    result["output_contract_raw"] = brief.get("output_contract")
    if unmapped:
        result["unmapped_contract_fields"] = unmapped
        result["limits"].append("output_contract fields that could not be resolved by name "
                                "were left null (unmapped_contract_fields)")

    json.dump(result, open(os.path.join(out_dir, "result.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print(json.dumps({"status": status, "out": out_dir,
                      "artifacts": list(arts_rel),
                      "marks": f"{rec.get('marks_matched',0)}/{rec.get('marks_total',0)}"},
                     ensure_ascii=False))
    return 0 if status == "success" else 2


def write_marks(path, rec):
    fields = ["mark_id", "panel", "series", "row", "column", "source_value",
              "recovered", "rel_error", "status"]
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for r in rec.get("rows", []):
            row = dict(r)
            row["source_value"] = r.get("source_value")
            w.writerow(row)


if __name__ == "__main__":
    sys.exit(main())
