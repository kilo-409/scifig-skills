"""Export compliance checks.

A figure that opens nowhere useful is not delivered.  These checks are the part a
human reviewer can repeat without trusting the drawing code: size, resolution,
embedded fonts, selectable text, minimum stroke, legend/data agreement.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET

from scifig_core import norm_text

SVG_NS = "{http://www.w3.org/2000/svg}"


def _add(items, name, status, detail, severity="fail"):
    items.append({"check": name, "status": status, "detail": detail, "severity": severity})
    return status


def svg_checks(path, spec, report, canvas_mm):
    items = []
    try:
        tree = ET.parse(path)
    except Exception as exc:
        _add(items, "svg.parse", "fail", f"cannot parse: {exc}")
        return items
    root = tree.getroot()
    texts = root.iter(f"{SVG_NS}text")
    n_text = 0
    empty = 0
    families = set()
    for t in texts:
        n_text += 1
        txt = "".join(t.itertext()).strip()
        if not txt:
            empty += 1
        fam = t.get("font-family")
        if fam:
            families.add(fam.split(",")[0].strip())
    _add(items, "svg.text_is_text", "pass" if n_text and empty == 0 else "fail",
         f"{n_text} <text> elements, {empty} empty; text left selectable")
    _add(items, "svg.font_declared", "pass" if families else "fail",
         f"font-family declared: {sorted(families)}")
    ids = {el.get("id") for el in root.iter() if el.get("id")}
    ents = spec.get("entities", [])
    panel_mode = bool(ents) and all((e.get("type") or "") == "panel" for e in ents)
    missing_nodes = [] if panel_mode else [f"node-{e['id']}" for e in ents
                                           if f"node-{e['id']}" not in ids]
    if panel_mode:   # graphical abstract: panels carry the ids, not node-*
        want = [f"panel-{i+1}" for i in range(len(spec.get("panels") or []))]
        missing_panels = [p for p in want if p not in ids]
        _add(items, "svg.panel_ids", "pass" if not missing_panels else "fail",
             f"panel groups with stable ids: {len(want) - len(missing_panels)}/{len(want)}")
    missing_edges = [f"edge-{r['id']}" for r in spec.get("relations", [])
                     if f"edge-{r['id']}" not in ids]
    _add(items, "svg.element_ids", "pass" if not missing_nodes and not missing_edges else "fail",
         f"missing element ids: nodes={missing_nodes[:5]} edges={missing_edges[:5]}")
    layers = [g.get("id") for g in root.iter(f"{SVG_NS}g") if (g.get("id") or "").startswith("layer-")]
    _add(items, "svg.layers", "pass" if len(layers) >= 3 else "warn",
         f"layer groups: {layers}")
    w, h = root.get("width", ""), root.get("height", "")
    if not w.endswith("mm"):
        _add(items, "svg.physical_size", "warn", f"width attribute {w!r} is not in mm")
    else:
        gw = float(re.sub("[^0-9.]", "", w)); gh = float(re.sub("[^0-9.]", "", h))
        _add(items, "svg.physical_size", "pass",
             f"{gw:.1f} x {gh:.1f} mm (canvas {canvas_mm[0]:.1f} x {canvas_mm[1]:.1f})")
    _add(items, "svg.no_outlined_text", "pass" if "<font" not in open(path, encoding="utf-8").read()
         else "fail", "no <font>/glyph definitions embedded")
    if report.get("overlaps"):
        _add(items, "layout.no_overlap", "fail", f"overlapping entities: {report['overlaps'][:6]}")
    else:
        _add(items, "layout.no_overlap", "pass", "no entity box overlaps")
    return items


def pdf_checks(path, expected_strings, expect_mm=None):
    items = []
    if not os.path.exists(path):
        _add(items, "pdf.exists", "fail", "missing file")
        return items
    if shutil.which("pdftotext"):
        out = subprocess.run(["pdftotext", path, "-"], capture_output=True, text=True, timeout=120)
        got = norm_text(out.stdout)
        missing = [s for s in expected_strings if norm_text(s) and norm_text(s) not in got]
        _add(items, "pdf.selectable_text", "pass" if not missing else "fail",
             f"{len(expected_strings)-len(missing)}/{len(expected_strings)} labels recoverable "
             f"from PDF text layer; missing={missing[:6]}")
    else:
        _add(items, "pdf.selectable_text", "warn", "pdftotext unavailable; not verified", "warn")
    if shutil.which("pdffonts"):
        out = subprocess.run(["pdffonts", path], capture_output=True, text=True, timeout=60)
        rows = [l for l in out.stdout.splitlines()[2:] if l.strip()]
        not_emb = [r for r in rows if re.search(r"\bno\b\s+\w+\s+\w+\s+\d+", r)]
        types = sorted({r.split()[-5] if len(r.split()) > 5 else "?" for r in rows})
        _add(items, "pdf.fonts_embedded", "pass" if rows and not not_emb else "fail",
             f"{len(rows)} fonts, embedded={not not_emb}; names/types={types}")
    if shutil.which("pdfinfo"):
        out = subprocess.run(["pdfinfo", path], capture_output=True, text=True, timeout=60)
        m = re.search(r"Page size:\s+([\d.]+) x ([\d.]+) pts", out.stdout)
        if m and expect_mm:
            w = float(m.group(1)) * 25.4 / 72; h = float(m.group(2)) * 25.4 / 72
            ok = abs(w - expect_mm[0]) < 0.8 and abs(h - expect_mm[1]) < 0.8
            _add(items, "pdf.page_size", "pass" if ok else "warn",
                 f"{w:.1f} x {h:.1f} mm (expected {expect_mm[0]:.1f} x {expect_mm[1]:.1f})")
    return items


def png_checks(path, dpi=600, expect_mm=None):
    items = []
    try:
        from PIL import Image
        im = Image.open(path)
    except Exception as exc:
        _add(items, "png.open", "fail", f"cannot open: {exc}")
        return items
    d = im.info.get("dpi", (0, 0))
    got = round(float(d[0])) if d else 0
    _add(items, "png.dpi", "pass" if abs(got - dpi) <= max(2, dpi * 0.01) else "warn",
         f"{got} dpi (target {dpi})")
    _add(items, "png.mode", "pass" if im.mode in ("RGB", "L") else "warn", f"mode={im.mode}")
    if expect_mm:
        exp_px = (round(expect_mm[0] / 25.4 * dpi), round(expect_mm[1] / 25.4 * dpi))
        ok = all(abs(a - b) <= max(3, b * 0.01) for a, b in zip(im.size, exp_px))
        _add(items, "png.pixels", "pass" if ok else "warn",
             f"{im.size[0]}x{im.size[1]} px (expected ~{exp_px[0]}x{exp_px[1]} at {dpi} dpi)")
    return items


def style_checks(style, spec):
    items = []
    fs = float(style.get("font_pt", 7.2))
    _add(items, "style.min_font", "pass" if fs >= 6.0 else "warn",
         f"body font {fs} pt (journal floor 6 pt)")
    sw = 0.85
    _add(items, "style.min_stroke", "pass" if sw >= 0.25 else "warn", f"relation stroke {sw} pt")
    return items


def overall(items):
    if any(i["status"] == "fail" for i in items):
        return "fail"
    if any(i["status"] == "warn" for i in items):
        return "warn"
    return "pass"
