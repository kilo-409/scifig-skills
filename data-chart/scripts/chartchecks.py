"""Checks that decide whether a chart may be called correct.

Three layers:
  1. data -> mark : every drawn mark traces to a table cell (marks.csv);
  2. mark -> data : the exported SVG is re-read and each mark inverted (chartlib.recover);
  3. annotation & export : units, legend, ticks, missing values, overlap, fonts, dpi.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess

import numpy as np

from chartlib import header_unit, PALETTE


def _add(items, name, status, detail, severity="fail"):
    items.append({"check": name, "status": status, "detail": detail, "severity": severity})


def value_checks(rec):
    items = []
    total, ok = rec.get("marks_total", 0), rec.get("marks_matched", 0)
    ratio = (ok / total) if total else 0
    _add(items, "marks.roundtrip",
         "pass" if total and ratio >= 0.999 else ("warn" if ratio >= 0.98 else "fail"),
         f"{ok}/{total} marks re-read from SVG and inside the plotted range "
         f"(max rel err {rec.get('max_rel_error', 0):.2e}; "
         f"{sum(1 for r in rec.get('rows', []) if r['status'] == 'outside_axis')} outside axis)")
    bad = [r for r in rec.get("rows", []) if r["status"] not in ("match",)]
    if bad:
        _add(items, "marks.unmatched", "warn",
             f"{len(bad)} mark(s) not recovered, e.g. "
             + ", ".join(f"{r['mark_id']}:{r['status']}" for r in bad[:4]), "warn")
    return items


def legend_checks(manifests):
    items = []
    for man in manifests:
        labels = man.get("series_labels") or []
        legend = man.get("legend") or []
        tag = f"panel {man.get('panel') or '-'}"
        if len(labels) > 1 or legend:
            same = [str(x) for x in labels] == [str(x) for x in legend] or not legend
            _add(items, "legend.series_alignment", "pass" if same else "fail",
                 f"{tag}: plotted series {labels} vs legend entries {legend}")
        cols = man.get("y_columns") or []
        if len(cols) != len(set(cols)):
            _add(items, "legend.duplicate_columns", "fail",
                 f"{tag}: duplicate y columns {cols}")
    return items


def unit_checks(manifests):
    items = []
    for man in manifests:
        tag = f"panel {man.get('panel') or '-'}"
        unit = man.get("unit")
        ylab = man.get("ylabel") or ""
        if unit:
            ok = unit in ylab
            _add(items, "axis.unit_in_label", "pass" if ok else "fail",
                 f"{tag}: unit {unit!r} {'present in' if ok else 'missing from'} axis label {ylab!r}")
        cols = man.get("y_columns") or []
        for c in cols:
            hu = header_unit(c)
            if hu and unit and hu != unit:
                _add(items, "axis.unit_matches_header", "warn",
                     f"{tag}: column header unit {hu!r} differs from axis unit {unit!r}", "warn")
                break
        if man.get("yscale") == "log":
            lo = man.get("ylim") or [0, 1]
            if lo[0] <= 0:
                _add(items, "axis.log_scale", "fail",
                     f"{tag}: log axis with non-positive limit {lo[0]}")
    return items


def range_checks(manifests, marks):
    items = []
    for man in manifests:
        vals = [m["value"] for m in marks
                if (m.get("panel") or "") == (man.get("panel") or "")
                and m.get("value") is not None and m.get("row_label") is None]
        if not vals:
            continue
        lo, hi = min(vals), max(vals)
        ylim = man.get("ylim") or [0, 1]
        covered = ylim[0] <= lo + 1e-9 and ylim[1] >= hi - 1e-9
        bars = (man.get("type") or "").startswith(("bar", "stacked", "column"))
        _add(items, "axis.range_covers_data", "pass" if covered else "warn",
             f"panel {man.get('panel') or '-'}: data {lo:.4g}..{hi:.4g}, axis {ylim[0]:.4g}..{ylim[1]:.4g}",
             "warn")
        if bars and lo >= 0:
            if ylim[0] > 0:
                _add(items, "axis.bar_baseline", "warn",
                     f"bar axis is truncated at {ylim[0]:.3g} (data start {lo:.3g}); "
                     f"bar lengths no longer encode ratios", "warn")
            elif ylim[0] < 0:
                _add(items, "axis.bar_baseline", "warn",
                     f"bar axis starts below zero ({ylim[0]:.3g}), adding empty space", "warn")
            else:
                _add(items, "axis.bar_baseline", "pass", "bar axis starts at zero")
    return items


def error_checks(manifests, marks, cspec):
    items = []
    for man in manifests:
        tag = f"panel {man.get('panel') or '-'}"
        err = man.get("error") or (cspec.get("error") or {})
        panel = man.get("panel") or ""
        used = [m for m in marks if m.get("error") is not None
                and (m.get("panel") or "") == panel]
        declared = bool(err.get("columns"))
        if declared and not used:
            _add(items, "errorbars.present", "fail",
                 f"{tag}: error columns declared but no error bar was drawn")
            continue
        if not used:
            continue
        sem = err.get("semantics") or used[0].get("error_semantics")
        ok = sem in ("sd", "sem", "se", "ci95", "ci", "range")
        _add(items, "errorbars.semantics", "pass" if ok else "warn",
             f"{tag}: {len(used)} error bars, semantics={sem!r}")
        n = err.get("n")
        _add(items, "errorbars.sample_size", "pass" if n else "warn",
             f"{tag}: n={n}" if n else f"{tag}: sample size n not declared", "warn")
    return items


def missing_checks(data_info):
    items = []
    miss = {k: v for k, v in (data_info.get("missing_per_column") or {}).items() if v}
    if miss:
        _add(items, "data.missing_values", "warn",
             f"empty cells: {miss} (marks omitted; see issues)", "warn")
    else:
        _add(items, "data.missing_values", "pass", "no empty cells in source table")
    return items


def entity_name_checks(marks, materials_text):
    """Category labels that appear nowhere in the materials are likely typos."""
    items = []
    if not materials_text:
        return items
    import unicodedata
    norm = unicodedata.normalize("NFKC", materials_text).lower().replace(" ", "")
    names = sorted({str(m.get("x")) for m in marks if m.get("x")})
    try:  # numeric x (time, dose) is not an entity name
        names = [n for n in names if not re.fullmatch(r"[-+]?\d+(?:\.\d+)?", n)]
    except Exception:
        pass
    unknown = [n for n in names if n and n.replace(" ", "").lower() not in norm]
    if unknown:
        _add(items, "label.entity_in_materials", "warn",
             f"{len(unknown)} category label(s) not found verbatim in materials: {unknown[:5]}",
             "warn")
    else:
        _add(items, "label.entity_in_materials", "pass",
             f"{len(names)} category labels found in materials")
    return items


def overlap_checks(fig, axes):
    """Adjacent tick labels must not collide."""
    items = []
    fig.canvas.draw()
    r = fig.canvas.get_renderer()
    for i, ax in enumerate(axes):
        labs = [t for t in ax.get_xticklabels() if t.get_text()]
        boxes = []
        for t in labs:
            try:
                boxes.append(t.get_window_extent(renderer=r))
            except Exception:
                pass
        clash = 0
        for a, b in zip(boxes, boxes[1:]):
            if a.overlaps(b):
                clash += 1
        _add(items, "annotations.tick_overlap",
             "pass" if clash == 0 else "warn",
             f"axis {i+1}: {clash} overlapping x tick label pair(s)"
             + ("" if clash == 0 else "; rotate or shorten labels"), "warn")
    return items


def svg_checks(path, marks_total):
    items = []
    try:
        s = open(path, encoding="utf-8").read()
    except Exception as exc:
        _add(items, "svg.readable", "fail", str(exc))
        return items
    n_text = len(re.findall(r"<text", s))
    n_marks = len(re.findall(r'<g id="mark-', s))
    _add(items, "svg.text_is_text", "pass" if n_text else "fail",
         f"{n_text} <text> elements (axis/legend labels stay editable)")
    _add(items, "svg.mark_ids", "pass" if n_marks >= marks_total else "warn",
         f"{n_marks} mark groups with stable ids for {marks_total} marks", "warn")
    _add(items, "svg.no_outlined_text", "pass" if "<font" not in s else "fail",
         "no glyph outlines embedded")
    return items


def pdf_checks(path, expected):
    items = []
    if not os.path.exists(path):
        _add(items, "pdf.exists", "fail", "missing")
        return items
    if shutil.which("pdftotext"):
        out = subprocess.run(["pdftotext", path, "-"], capture_output=True, text=True,
                             timeout=120).stdout
        flat = re.sub(r"\s+", "", out)
        miss = [e for e in expected if e and re.sub(r"\s+", "", e) not in flat]
        _add(items, "pdf.text_recoverable", "pass" if not miss else "fail",
             f"{len(expected)-len(miss)}/{len(expected)} labels readable from PDF; "
             f"missing={miss[:5]}")
    if shutil.which("pdffonts"):
        out = subprocess.run(["pdffonts", path], capture_output=True, text=True,
                             timeout=60).stdout
        rows = [l for l in out.splitlines()[2:] if l.strip()]
        notemb = [r for r in rows if re.search(r"\bno\s+\w+\s+\w+\s+\d+", r)]
        _add(items, "pdf.fonts_embedded", "pass" if rows and not notemb else "fail",
             f"{len(rows)} font(s), unembedded={len(notemb)}")
    return items


def png_checks(path, dpi, size_mm):
    items = []
    try:
        from PIL import Image
        im = Image.open(path)
    except Exception as exc:
        _add(items, "png.open", "fail", str(exc))
        return items
    got = round(float(im.info.get("dpi", (0, 0))[0]))
    _add(items, "png.dpi", "pass" if abs(got - dpi) <= max(2, dpi * 0.01) else "fail",
         f"{got} dpi (target {dpi})")
    _add(items, "png.mode", "pass" if im.mode == "RGB" else "warn", f"mode={im.mode}", "warn")
    exp = (round(size_mm[0] / 25.4 * dpi), round(size_mm[1] / 25.4 * dpi))
    ok = all(abs(a - b) <= max(3, b * 0.02) for a, b in zip(im.size, exp))
    _add(items, "png.pixels", "pass" if ok else "warn",
         f"{im.size[0]}x{im.size[1]} px, expected ~{exp[0]}x{exp[1]}", "warn")
    return items


def overall(items):
    if any(i["status"] == "fail" for i in items):
        return "fail"
    if any(i["status"] == "warn" for i in items):
        return "warn"
    return "pass"
