#!/usr/bin/env python3
"""scifig run -- case materials to editable figure plus compliant exports.

    python3 run.py --input /input --out /app/output
    python3 run.py --input /input --out /app/output --spec /app/work/spec.json

Exit codes: 0 success, 2 partial (artifact written, unresolved issue), 3 failed.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import scifig_checks as checks
import scifig_export as exporter
import scifig_ingest as ingest
import scifig_layout as layout
import scifig_spec as specmod
from scifig_core import FontBook


def log_event(path, **kw):
    kw["ts"] = _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(kw, ensure_ascii=False) + "\n")


def find_case(input_dir):
    for nm in ("case.json", "input.json", "task.json"):
        p = os.path.join(input_dir, nm)
        if os.path.exists(p):
            return p
    for root, _, names in os.walk(input_dir):
        for nm in names:
            if nm.endswith(".json") and "case" in nm.lower():
                return os.path.join(root, nm)
    return None


def find_task(input_dir):
    for nm in ("task.md", "TASK.md", "README.md"):
        p = os.path.join(input_dir, nm)
        if os.path.exists(p):
            return p
    return None


def assemble_result(case_id, status, brief, artifacts, evidence, checks_obj,
                    mapping, uncertainty, change_log, limits, stats):
    oc = brief.get("output_contract") or {}
    result = {
        "case_id": case_id,
        "status": status,
        "figure_kind": (brief.get("spec_kind") or "relationship_schematic"),
        "primary_result": {
            "artifacts": artifacts,
            "canvas_mm": stats.get("canvas_mm"),
            **stats,
        },
        "evidence": evidence,
        "data_mapping": mapping,
        "export_checks": checks_obj,
        "sources": brief.get("sources", []),
        "uncertainty": uncertainty,
        "change_log": change_log,
        "limits": limits,
        "generated_by": {"tool": "scifig", "version": "1.0.0",
                         "scripts": "scripts/*.py", "python": sys.version.split()[0]},
    }
    result["primary_result"].pop("_canvas_mm", None)

    fields = []
    if isinstance(oc, dict):
        fields = list(oc.keys())
    elif isinstance(oc, list):
        fields = [f if isinstance(f, str) else (f.get("name") or f.get("field") or "")
                  for f in oc]
    unmapped = []
    for f in [x for x in fields if x]:
        v = contract_value(f, result, artifacts, checks_obj, evidence, status, case_id)
        if v is None:
            unmapped.append(f)
            result[f] = None
        else:
            result[f] = v
    if unmapped:
        result["unmapped_contract_fields"] = unmapped
        result["limits"].append(
            "output_contract fields not resolvable by name were left null and listed in "
            "unmapped_contract_fields rather than filled with guessed content")
    result["output_contract_raw"] = oc
    return result


def contract_value(field, result, artifacts, checks_obj, evidence, status, case_id):
    f = field.lower()
    if f in ("case_id", "id", "case"):
        return case_id
    if "status" in f or "outcome" in f:
        return status
    if "svg" in f or ("source" in f and "editable" in f) or "edit" in f:
        return artifacts.get("svg") or artifacts.get("chart_svg")
    if "pdf" in f:
        return artifacts.get("pdf")
    if "png" in f or "preview" in f or "render" in f:
        return artifacts.get("png")
    if "tif" in f:
        return artifacts.get("tiff")
    if "eps" in f:
        return artifacts.get("eps")
    if "check" in f or "compliance" in f:
        return checks_obj
    if "evidence" in f or "provenance" in f or "source" in f:
        return evidence
    if "mapping" in f or "legend" in f or "data" in f:
        return result.get("data_mapping")
    if "uncertain" in f:
        return result.get("uncertainty")
    if "change" in f or "revision" in f:
        return result.get("change_log")
    if "limit" in f:
        return result.get("limits")
    if "artifact" in f or "file" in f or "output" in f or "figure" in f:
        return artifacts
    if "note" in f or "summary" in f or "caption" in f:
        return result.get("summary")
    return None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--spec", default=None, help="figure spec json")
    ap.add_argument("--case", default=None)
    ap.add_argument("--task", default=None)
    ap.add_argument("--formats", default=None)
    ap.add_argument("--dpi", type=int, default=None)
    ap.add_argument("--style", default=None)
    args = ap.parse_args(argv)

    in_dir = os.path.abspath(args.input)
    if not os.path.isdir(in_dir):
        for alt in ("/app/input", "/input", os.getcwd()):
            if os.path.isdir(alt):
                in_dir = alt
                break
    out_dir = os.path.abspath(args.out)
    os.makedirs(out_dir, exist_ok=True)
    os.makedirs(os.path.join(out_dir, "figures"), exist_ok=True)
    os.makedirs(os.path.join(out_dir, "source"), exist_ok=True)
    os.makedirs(os.path.join(out_dir, "evidence"), exist_ok=True)
    os.makedirs(os.path.join(out_dir, "checks"), exist_ok=True)
    cfgp = os.path.join(out_dir, "source", "run_config.json")
    cfg = {}
    if os.path.exists(cfgp):
        try:
            cfg = json.load(open(cfgp, encoding="utf-8"))
        except Exception:
            cfg = {}
    args.formats = args.formats or cfg.get("formats") or "svg,pdf,png"
    args.dpi = args.dpi or int(cfg.get("dpi") or 600)
    cfg.update({"formats": args.formats, "dpi": args.dpi})
    os.makedirs(os.path.dirname(cfgp), exist_ok=True)
    with open(cfgp, "w", encoding="utf-8") as fh:
        json.dump(cfg, fh, ensure_ascii=False, indent=1)
    logp = os.path.join(out_dir, "run_log.jsonl")
    log_event(logp, event="start", input=in_dir, out=out_dir)

    case_path = args.case or find_case(in_dir)
    task_path = args.task or find_task(in_dir)
    brief = ingest.ingest(in_dir, case_path, task_path, exclude_dirs=(out_dir,))
    brief["input_case"] = case_path
    brief["input_task"] = task_path
    ingest.write_source_dump(brief, os.path.join(out_dir, "evidence", "source_text.md"))
    with open(os.path.join(out_dir, "evidence", "sources.json"), "w", encoding="utf-8") as fh:
        json.dump({"case_id": brief["case_id"], "sources": brief["sources"],
                   "constraints": brief["constraints"],
                   "note_list": brief["notes"]}, fh, ensure_ascii=False, indent=1)
    log_event(logp, event="ingest", sources=len(brief["sources"]),
              chars=sum(len(p["text"]) for s in brief["source_index"].values() for p in s.get("pages", [])))

    spec_path = args.spec or os.path.join(out_dir, "source", "figure_spec.json")
    if not os.path.exists(spec_path):
        tmpl = build_template(brief, in_dir)
        with open(os.path.join(out_dir, "source", "figure_spec.template.json"), "w",
                  encoding="utf-8") as fh:
            json.dump(tmpl, fh, ensure_ascii=False, indent=1)
        res = {
            "case_id": brief["case_id"], "status": "partial",
            "reason": "figure spec not supplied",
            "next_step": ("Read evidence/source_text.md, then write source/figure_spec.json "
                          "(shape in source/figure_spec.template.json and "
                          "../references/spec_format.md) and rerun run.py --spec."),
            "sources": brief["sources"],
            "constraints": brief["constraints"],
            "limits": ["no figure rendered: entity/relation spec was not provided"],
            "evidence": [],
        }
        with open(os.path.join(out_dir, "result.json"), "w", encoding="utf-8") as fh:
            json.dump(res, fh, ensure_ascii=False, indent=1)
        log_event(logp, event="no_spec")
        print(json.dumps({"status": "partial", "reason": "no spec",
                          "template": os.path.join(out_dir, "source",
                                                   "figure_spec.template.json")},
                         ensure_ascii=False))
        return 2

    spec = specmod.load(spec_path)
    spec.setdefault("case_id", brief["case_id"])
    if (spec.get("kind") or "").lower() in ("graphical_abstract", "ga") and \
            not spec.get("entities"):
        # each panel states a claim, so it must survive the same evidence gate
        spec["entities"] = [
            {"id": p.get("id") or f"P{i+1}", "label": p.get("label", ""),
             "type": "panel", "evidence": p.get("evidence", {})}
            for i, p in enumerate(spec.get("panels") or [])]
    spec = specmod.normalize(spec)
    canon_spec = os.path.join(out_dir, "source", "figure_spec.json")
    if os.path.abspath(spec_path) != os.path.abspath(canon_spec):
        os.makedirs(os.path.dirname(canon_spec), exist_ok=True)
        with open(canon_spec, "w", encoding="utf-8") as fh:
            json.dump(spec, fh, ensure_ascii=False, indent=1)
    kind0 = (spec.get("kind") or "relationship_schematic").lower()
    brief["spec_kind"] = kind0
    validation = specmod.validate(spec, brief, kind=kind0)
    case_id = spec.get("case_id") or brief["case_id"]
    with open(os.path.join(out_dir, "checks", "validation.json"), "w", encoding="utf-8") as fh:
        json.dump(validation, fh, ensure_ascii=False, indent=1)
    write_csv(os.path.join(out_dir, "evidence", "evidence.csv"), validation["evidence"],
              ["element", "label", "source", "locator", "quote", "status", "detail"])
    write_csv(os.path.join(out_dir, "evidence", "numbers.csv"), validation["numbers"],
              ["element", "token", "status"])
    log_event(logp, event="validate", errors=len(validation["errors"]),
              warnings=len(validation["warnings"]))

    fonts = FontBook(workdir=os.path.join(out_dir, "source", "fonts"))
    style = layout.DEFAULT_STYLE
    if args.style and os.path.exists(args.style):
        with open(args.style, encoding="utf-8") as fh:
            style = dict(style, **json.load(fh))

    artifacts, mapping, stats, scene_report = {}, {}, {}, {}
    kind = (spec.get("kind") or "relationship_schematic").lower()
    formats = [f.strip().lower() for f in args.formats.split(",") if f.strip()]
    fig_id = spec.get("figure_id") or "figure"

    if kind in ("graphical_abstract", "ga"):
        import scifig_ga as gamod
        gaspec = dict(spec)
        gaspec.setdefault("figure_id", fig_id)
        out_fig = os.path.join(out_dir, "figures")
        first = gamod.render(gaspec, fonts, style, out_dir=out_fig, formats=formats,
                             dpi=args.dpi)
        second = gamod.render(gaspec, fonts, style, out_dir=os.path.join(out_dir, "work", "rerun"),
                              formats=("svg",), dpi=args.dpi)
        twice = gamod.svg_digest(first["artifacts"]["svg"]) == \
                gamod.svg_digest(second["artifacts"]["svg"])
        cv = first["canvas"]
        artifacts = {k: v for k, v in first["artifacts"].items()}
        artifacts["_canvas_mm"] = [round(first["size_mm"][0], 2), round(first["size_mm"][1], 2)]
        mapping = {"panels": [p.get("id", f"P{i+1}") for i, p in enumerate(spec.get("panels") or [])]}
        stats = {"panels": len(spec.get("panels") or []),
                 "canvas_mm": [round(first["size_mm"][0], 1), round(first["size_mm"][1], 1)],
                 "words": gamod.count_words(gaspec),
                 "deterministic": twice}
        gen_items = gamod.checks(gaspec, fonts, first["size_mm"], svg_path=first["artifacts"]["svg"],
                                 rendered_twice=twice)
        scene_report = {"nodes": {}, "edges": {}}
    elif kind in ("chart", "plot", "graph"):

        import scifig_chart as chartmod
        chart = dict(spec.get("chart") or spec)
        chart.setdefault("figure_id", fig_id)
        data = chart.get("data")
        if data and not os.path.isabs(data):
            cand = os.path.join(in_dir, data)
            chart["data"] = cand if os.path.exists(cand) else data
        cres = chartmod.render(chart, os.path.join(out_dir, "figures"), fonts,
                               dpi=args.dpi, formats=formats)
        if cres["status"] != "success":
            artifacts = {}
            validation["errors"].extend(cres["errors"])
        artifacts = {("chart_" + k if k in ("svg", "pdf", "png", "tiff") else k): v
                     for k, v in cres["artifacts"].items()}
        artifacts["chart_spec"] = os.path.join(out_dir, "source", "chart_spec.json")
        with open(artifacts["chart_spec"], "w", encoding="utf-8") as fh:
            json.dump({k: v for k, v in chart.items() if not k.startswith("_")},
                      fh, ensure_ascii=False, indent=1)
        mapping = cres["mapping"]
        stats = {"series": len(cres["mapping"].get("series", [])),
                 "rows": cres["mapping"].get("data", {}).get("rows"),
                 "canvas_mm": [round(cres["canvas_mm"][0], 1), round(cres["canvas_mm"][1], 1)]}
        if "svg" in cres["artifacts"]:
            artifacts["svg"] = cres["artifacts"]["svg"]
        gen_items = []
    else:
        cv, scene_report = layout.build(spec, fonts, style)
        with open(os.path.join(out_dir, "source", "scene.json"), "w", encoding="utf-8") as fh:
            json.dump({"canvas_mm": [cv.w, cv.h], "items": [i.to_json() for i in cv.items],
                       "meta": cv.meta}, fh, ensure_ascii=False, indent=1)
        svg_path = os.path.join(out_dir, "figures", f"{fig_id}.svg")
        cv.write_svg(svg_path)
        artifacts["svg"] = svg_path
        pdf_path = os.path.join(out_dir, "figures", f"{fig_id}.pdf")
        png_path = os.path.join(out_dir, "figures", f"{fig_id}.png")
        eps_path = os.path.join(out_dir, "figures", f"{fig_id}.eps") if "eps" in formats else None
        tif_path = os.path.join(out_dir, "figures", f"{fig_id}.tif") if "tiff" in formats else None
        exporter.export(cv, fonts, pdf_path if "pdf" in formats else None,
                        png_path if ("png" in formats or tif_path) else None,
                        dpi=args.dpi, eps_path=eps_path, tiff_path=tif_path,
                        metadata={"Subject": brief["case_id"]})
        for k, p in (("pdf", pdf_path), ("png", png_path), ("eps", eps_path), ("tiff", tif_path)):
            if p and os.path.exists(p):
                artifacts[k] = p
        artifacts["_canvas_mm"] = [round(cv.w, 2), round(cv.h, 2)]
        mapping = {"entities": {n: b for n, b in list(scene_report["nodes"].items())[:200]},
                   "legend": build_legend_summary(spec)}
        stats = {"entities": len(spec["entities"]), "relations": len(spec["relations"]),
                 "groups": len(spec["groups"]), "canvas_mm": [round(cv.w, 1), round(cv.h, 1)]}
        gen_items = []

    # ---- export checks
    canvas_mm = artifacts.get("_canvas_mm") or ([0, 0])
    items = checks.style_checks(style, spec)
    items += list(gen_items)
    if kind not in ("chart", "plot", "graph"):
        items += checks.svg_checks(artifacts["svg"], spec, scene_report, canvas_mm)
        expected = [e.get("label", "") for e in spec.get("entities", [])] + [spec.get("title", "")]
        if "pdf" in artifacts:
            items += checks.pdf_checks(artifacts["pdf"], expected, canvas_mm)
        if "png" in artifacts:
            items += checks.png_checks(artifacts["png"], args.dpi, canvas_mm)
    else:
        if "pdf" in artifacts:
            items += checks.pdf_checks(artifacts["pdf"], [], None)
        if "png" in artifacts:
            items += checks.png_checks(artifacts["png"], args.dpi,
                                       (cres["canvas_mm"][0], cres["canvas_mm"][1]))
    checks_obj = {"overall": checks.overall(items), "dpi": args.dpi,
                  "formats": formats, "items": items}
    with open(os.path.join(out_dir, "checks", "checks.json"), "w", encoding="utf-8") as fh:
        json.dump(checks_obj, fh, ensure_ascii=False, indent=1)

    # ---- status
    status = "success"
    limits, uncertainty = [], []
    if validation["errors"]:
        status = "partial"
        limits.append(f"{len(validation['errors'])} structural/provenance error(s); "
                      f"see checks/validation.json")
    if checks_obj["overall"] == "fail":
        status = "partial"
        limits.append("one or more export checks failed; see checks/checks.json")
    if not artifacts.get("svg"):
        status = "failed"
        limits.append("no editable vector source was produced")
    for w in validation["warnings"][:20]:
        uncertainty.append({"issue": w, "impact": "figure element may mis-state the source",
                            "action": "re-read the cited passage and correct the spec"})
    for it in items:
        if it["status"] in ("fail", "warn"):
            uncertainty.append({"issue": f"{it['check']}: {it['detail']}",
                                "impact": "export may not meet journal requirement",
                                "action": "adjust style/export settings and re-run"})

    change_log = [{"revision": spec.get("revision", 1), "action": "created",
                   "detail": f"rendered from {os.path.basename(spec_path)}",
                   "artifacts": [os.path.basename(p) for p in artifacts.values() if isinstance(p, str)]}]
    if os.path.exists(os.path.join(out_dir, "source", "change_log.json")):
        with open(os.path.join(out_dir, "source", "change_log.json"), encoding="utf-8") as fh:
            change_log = json.load(fh)

    artifacts.pop("_canvas_mm", None)
    artifacts = {k: os.path.relpath(v, out_dir) if isinstance(v, str) and os.path.isabs(v) else v
                 for k, v in artifacts.items()}
    result = assemble_result(case_id, status, brief, artifacts,
                             validation["evidence"], checks_obj, mapping,
                             uncertainty, change_log, limits,
                             dict(stats, validation=validation["stats"]))
    result["summary"] = summarise(spec, status, kind)
    result["constraints"] = brief["constraints"]
    result["source_text_dump"] = "evidence/source_text.md"
    with open(os.path.join(out_dir, "result.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=1)
    log_event(logp, event="done", status=status, checks=checks_obj["overall"])
    print(json.dumps({"status": status, "out": out_dir,
                      "artifacts": list(artifacts)}, ensure_ascii=False))
    return 0 if status == "success" else 2


def summarise(spec, status, kind):
    if kind in ("chart", "plot", "graph"):
        ch = spec.get("chart") or spec
        return (f"chart ({ch.get('chart_type', 'line')}) with "
                f"{len(ch.get('series', []))} series from {os.path.basename(str(ch.get('data', '')))}"
                f"; status={status}")
    return (f"{kind} with {len(spec.get('entities', []))} entities and "
            f"{len(spec.get('relations', []))} typed relations; status={status}")


def build_legend_summary(spec):
    rels = sorted({r.get("type") for r in spec.get("relations", [])})
    return {"relation_types": rels,
            "entries": [{"type": t, "glyph": layout.REL[t]["glyph"],
                         "label": layout.REL[t]["label"]} for t in rels if t in layout.REL]}


def build_template(brief, in_dir):
    """A skeleton spec with the case's own sources pre-filled (no invented content)."""
    src = brief["sources"][0]["path"] if brief["sources"] else "source.pdf"
    return {
        "case_id": brief["case_id"],
        "figure_id": "figure",
        "kind": "relationship_schematic",
        "title": "",
        "caption": "",
        "canvas": {"width_mm": brief["constraints"].get("width_mm", 180),
                   "height_mm": 120, "auto_expand": True},
        "direction": "LR",
        "entities": [
            {"id": "E1", "label": "<entity as named in the material>", "type": "protein",
             "group": "G1",
             "evidence": {"source": src, "locator": "p1",
                          "quote": "<verbatim sentence from the material>"}}
        ],
        "relations": [
            {"id": "R1", "from": "E1", "to": "E1", "type": "activate",
             "label": "",
             "evidence": {"source": src, "locator": "p1", "quote": "<verbatim sentence>"}}
        ],
        "groups": [{"id": "G1", "label": "<compartment/panel, or delete>",
                    "evidence": {"source": src, "locator": "p1", "quote": ""}}],
        "legend": {"show": True, "position": "bottom-right"},
        "notes": []
    }


def write_csv(path, rows, fields):
    import csv
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in fields})


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        traceback.print_exc()
        sys.exit(3)
