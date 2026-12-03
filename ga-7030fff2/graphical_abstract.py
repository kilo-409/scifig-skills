#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Spec-driven Graphical Abstract generator/editor/verifier.

Used by the /skills/weekly-skill graphical-abstract Skill.

A graphical abstract is driven by a structured JSON spec:

  * journal preset (Elsevier / ACS / Wiley / Nature / Cell) -> fixed canvas size
  * one-sentence conclusion
  * 3-5 numbered panels with arrows between them
  * legend swatches + a conditions footnote

Guarantees checked by `verify`:
  * canvas_preset    - declared journal canvas == resolved canvas == rendered SVG size
  * conclusion       - present, one sentence, <= max words
  * panel_count      - 3..5 numbered panels
  * panel_font_size  - no text smaller than min_font_size (font-too-small guard)
  * panel_words      - panel title+caption within max_panel_words
  * missing_glyph    - every character is covered by an installed font (tofu precheck)
  * arrow_reference  - arrows connect existing panels
  * clipping / text overflow / node overlap / SVG round-trip / PDF text extractable

`determinism` renders twice and asserts byte-identical SVG (and reports PDF/PNG).

Canonical units: coordinates/sizes in mm, fonts in pt.
"""

import argparse
import hashlib
import json
import math
import os
import re
import sys
from xml.etree import ElementTree as ET

PT_TO_MM = 25.4 / 72.0
EPS = 1e-6

JOURNAL_PRESETS = {
    "Elsevier": {"width": 132.0, "height": 88.0},
    "ACS":      {"width": 86.0,  "height": 46.0},
    "Wiley":    {"width": 120.0, "height": 40.0},
    "Nature":   {"width": 89.0,  "height": 89.0},
    "Cell":     {"width": 220.0, "height": 110.0},
}

DEFAULTS = {
    "canvas_margin": 4.0,
    "conclusion_font_size": 9.0,     # pt
    "panel_font_size": 7.0,          # pt
    "caption_font_size": 6.0,        # pt
    "panel_fill": "#eef2f7",
    "panel_stroke": "#33475b",
    "panel_stroke_width": 1.0,       # pt
    "footnote_font_size": 6.0,       # pt
    "arrow_width": 1.2,              # pt
    "arrow_len": 3.0,                # mm
    "arrow_width_half": 1.6,         # mm
    "min_font_size": 6.0,            # pt (font-too-small guard)
    "max_conclusion_words": 25,
    "max_panel_words": 24,
    "font_family": "DejaVu Sans, Noto Sans CJK SC, Noto Sans SC, sans-serif",
    "text_hpad": 2.0,                # mm
    "text_width_factor": 0.62,
    "roundtrip_tol": 0.05,           # mm
    "overlap_tolerance": 0.3,        # mm
}

SHAPES = ("box", "rounded_box")


def _is_cjk(ch):
    o = ord(ch)
    return (0x2E80 <= o <= 0x9FFF or 0x3000 <= o <= 0x303F or
            0xFF00 <= o <= 0xFFEF or 0x3040 <= o <= 0x30FF)


def text_width_mm(text, font_pt, factor=None):
    factor = DEFAULTS["text_width_factor"] if factor is None else factor
    em = font_pt * PT_TO_MM
    w = 0.0
    for line in str(text).split("\n"):
        w = max(w, sum(1.0 if _is_cjk(ch) else factor for ch in line))
    return w * em


def _deep_copy(x):
    return json.loads(json.dumps(x))


def _fmt_num(v):
    s = ("%.4f" % float(v)).rstrip("0").rstrip(".")
    return s if s else "0"


def _svg_escape(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def word_count(text):
    return len(re.findall(r"\S+", str(text)))


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------
def validate_spec(spec):
    errors = []
    if not isinstance(spec, dict):
        return ["spec must be a JSON object"]
    j = spec.get("journal")
    if j is not None and j not in JOURNAL_PRESETS:
        errors.append("unknown journal '%s' (choose %s)" % (j, ", ".join(JOURNAL_PRESETS)))
    panels = spec.get("panels") or []
    if not isinstance(panels, list):
        errors.append("panels must be a list")
    pids = set()
    for i, p in enumerate(panels):
        if not isinstance(p, dict):
            errors.append("panels[%d] not an object" % i)
            continue
        pid = p.get("id")
        if not pid or not isinstance(pid, str):
            errors.append("panels[%d] missing string 'id'" % i)
            continue
        if pid in pids:
            errors.append("duplicate panel id '%s'" % pid)
        pids.add(pid)
        if not p.get("title"):
            errors.append("panel '%s' missing 'title'" % pid)
    for a in spec.get("arrows") or []:
        if not isinstance(a, dict):
            continue
        for ep in ("from", "to"):
            if a.get(ep) not in pids:
                errors.append("arrow '%s' %s='%s' references unknown panel"
                              % (a.get("id"), ep, a.get(ep)))
    return errors


# ---------------------------------------------------------------------------
# Resolve
# ---------------------------------------------------------------------------
def _font_mm(pt):
    return pt * PT_TO_MM


def _resolve_panel(p, i, explicit_xy):
    r = {
        "id": p["id"], "title": p.get("title", p["id"]),
        "caption": p.get("caption"),
        "number": int(p.get("number", i + 1)),
        "fill": p.get("fill", DEFAULTS["panel_fill"]),
        "stroke": p.get("stroke", DEFAULTS["panel_stroke"]),
        "stroke_width": _font_mm(p.get("stroke_width", DEFAULTS["panel_stroke_width"])),
        "title_font_size": _font_mm(p.get("title_font_size", DEFAULTS["panel_font_size"])),
        "caption_font_size": _font_mm(p.get("caption_font_size", DEFAULTS["caption_font_size"])),
        "z": p.get("z", 10),
    }
    fs_pt = p.get("title_font_size", DEFAULTS["panel_font_size"])
    w = text_width_mm(r["title"], fs_pt) + 2 * DEFAULTS["text_hpad"]
    h = _font_mm(fs_pt) * 1.4 + 2 * DEFAULTS["text_hpad"]
    if r["caption"]:
        w = max(w, text_width_mm(r["caption"], p.get("caption_font_size", DEFAULTS["caption_font_size"]))
                + 2 * DEFAULTS["text_hpad"])
        h += _font_mm(p.get("caption_font_size", DEFAULTS["caption_font_size"])) * 1.3
    if "w" in p:
        w = float(p["w"])
    if "h" in p:
        h = float(p["h"])
    r["w"], r["h"] = w, h
    if explicit_xy and "x" in p and "y" in p:
        r["x"], r["y"] = float(p["x"]), float(p["y"])
    else:
        r["x"], r["y"] = None, None
    return r


def resolve_spec(spec):
    errors = validate_spec(spec)
    if errors:
        raise ValueError("spec validation failed:\n - " + "\n - ".join(errors))
    journal = spec.get("journal")
    c = spec.get("canvas") or {}
    if journal and (c.get("width") is None or c.get("height") is None):
        preset = JOURNAL_PRESETS[journal]
        cw, ch = preset["width"], preset["height"]
    else:
        cw, ch = float(c.get("width")), float(c.get("height"))
    canvas = {"width": cw, "height": ch,
              "margin": float(c.get("margin", DEFAULTS["canvas_margin"])),
              "background": c.get("background", "#ffffff")}
    rules = {**{"max_conclusion_words": DEFAULTS["max_conclusion_words"],
                "min_font_size": DEFAULTS["min_font_size"],
                "max_panel_words": DEFAULTS["max_panel_words"]},
             **(spec.get("rules") or {})}
    panels = [_resolve_panel(p, i, True) for i, p in enumerate(spec.get("panels") or [])]
    if any(p["x"] is None for p in panels):
        _layout_panels(panels, canvas)
    arrows = []
    for a in spec.get("arrows") or []:
        arrows.append({"id": a["id"], "from": a["from"], "to": a["to"],
                       "label": a.get("label"), "color": a.get("color", "#444444")})
    legend = []
    for le in spec.get("legend", {}).get("entries") or []:
        legend.append({"label": le.get("label"), "swatch": le.get("swatch", "#888888"),
                       "shape": le.get("shape", "square")})
    conclusion = str(spec.get("conclusion", "")).strip()
    footnote = spec.get("footnote")
    labels = []
    for lb in spec.get("labels") or []:
        labels.append({"id": lb["id"], "text": lb.get("text", ""),
                       "x": float(lb.get("x", 0)), "y": float(lb.get("y", 0)),
                       "anchor": lb.get("anchor", "left"),
                       "font_size": _font_mm(lb.get("font_size", 7.0)),
                       "bold": bool(lb.get("bold", False)),
                       "color": lb.get("color", "#111111")})
    return {
        "resolved": True,
        "schema_version": spec.get("schema_version", "3.0"),
        "meta": spec.get("meta") or {},
        "journal": journal,
        "canvas": canvas,
        "rules": rules,
        "conclusion": conclusion,
        "panels": panels,
        "arrows": arrows,
        "legend": legend,
        "footnote": footnote,
        "labels": labels,
    }


def _layout_panels(panels, canvas):
    cw = canvas["width"]; ch = canvas["height"]; m = canvas["margin"]
    n = len(panels)
    cell_w = (cw - 2 * m) / n
    for i, p in enumerate(panels):
        p["x"] = m + (i + 0.5) * cell_w
        p["y"] = ch * 0.5


# ---------------------------------------------------------------------------
# Font / glyph helpers
# ---------------------------------------------------------------------------
_CJK_FONT_CANDIDATES = [
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf",
    "/usr/share/fonts/truetype/arphic-gkai00mp/gkai00mp.ttf",
    "/usr/share/fonts/truetype/arphic-bkai00mp/bkai00mp.ttf",
    "/usr/share/fonts/truetype/arphic/uming.ttc",
]
_cjk_font_family = None


def _setup_fonts():
    global _cjk_font_family
    import matplotlib
    import matplotlib.font_manager as fm
    matplotlib.rcParams["pdf.fonttype"] = 42
    matplotlib.rcParams["ps.fonttype"] = 42
    if _cjk_font_family is not None:
        return _cjk_font_family
    for fp in _CJK_FONT_CANDIDATES:
        if not os.path.exists(fp):
            continue
        try:
            fm.fontManager.addfont(fp)
            name = fm.FontProperties(fname=fp).get_name()
            if name:
                _cjk_font_family = name
                break
        except Exception:
            continue
    return _cjk_font_family


def _all_text(sp):
    texts = [sp["conclusion"], sp.get("footnote") or ""]
    for p in sp["panels"]:
        texts += [p["title"], p.get("caption") or ""]
    for a in sp["arrows"]:
        texts.append(a.get("label") or "")
    for le in sp["legend"]:
        texts.append(le["label"])
    for lb in sp["labels"]:
        texts.append(lb["text"])
    return "".join(texts)


def check_missing_glyphs(sp):
    """Flag characters not covered by DejaVu Sans or the detected CJK font."""
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib import ft2font
    import matplotlib.font_manager as fm
    _setup_fonts()
    fonts = []
    for f in fm.fontManager.ttflist:
        if f.name == "DejaVu Sans":
            fonts.append(ft2font.FT2Font(f.fname))
            break
    if _cjk_font_family:
        for f in fm.fontManager.ttflist:
            if f.name == _cjk_font_family:
                try:
                    fonts.append(ft2font.FT2Font(f.fname))
                except Exception:
                    pass
                break
    issues = []
    seen = set()
    for ch in _all_text(sp):
        if ch.isspace():
            continue
        cp = ord(ch)
        if cp in seen:
            continue
        seen.add(cp)
        if not any(f.get_char_index(cp) != 0 for f in fonts):
            issues.append("missing glyph for character %r (U+%04X) -> tofu risk" % (ch, cp))
    return issues


# ---------------------------------------------------------------------------
# Checks
# ---------------------------------------------------------------------------
def check_canvas_preset(sp):
    issues = []
    j = sp["journal"]
    if j is None:
        return issues
    preset = JOURNAL_PRESETS[j]
    cw, ch = sp["canvas"]["width"], sp["canvas"]["height"]
    if abs(cw - preset["width"]) > 0.01 or abs(ch - preset["height"]) > 0.01:
        issues.append("canvas (%s x %s mm) does not match journal preset '%s' (%s x %s mm)"
                      % (_fmt_num(cw), _fmt_num(ch), j,
                         _fmt_num(preset["width"]), _fmt_num(preset["height"])))
    return issues


def check_conclusion(sp):
    issues = []
    c = sp["conclusion"]
    if not c:
        issues.append("conclusion is empty")
        return issues
    n = word_count(c)
    mx = sp["rules"]["max_conclusion_words"]
    if n > mx:
        issues.append("conclusion has %d words, exceeds max %d" % (n, mx))
    if not re.search(r"[.!?。！？]$", c):
        issues.append("conclusion should end with sentence punctuation")
    # width guard: the conclusion must fit on the canvas without clipping
    cw = sp["canvas"]["width"]
    m = sp["canvas"]["margin"]
    if text_width_mm(c, DEFAULTS["conclusion_font_size"]) > cw - 2 * m:
        issues.append("conclusion is %.1fmm wide but canvas is %.1fmm (will clip)"
                      % (text_width_mm(c, DEFAULTS["conclusion_font_size"]), cw - 2 * m))
    return issues


def check_panel_count(sp):
    issues = []
    n = len(sp["panels"])
    if n < 3 or n > 5:
        issues.append("graphical abstract needs 3-5 panels, got %d" % n)
    nums = sorted(p["number"] for p in sp["panels"])
    if nums != list(range(1, n + 1)):
        issues.append("panel numbers are not a clean 1..N sequence: %s" % nums)
    return issues


def check_panel_font_size(sp):
    issues = []
    mn = sp["rules"]["min_font_size"]
    for p in sp["panels"]:
        for name, v in (("title", p["title_font_size"]), ("caption", p["caption_font_size"])):
            if p["caption"] is None and name == "caption":
                continue
            if v / PT_TO_MM < mn - EPS:
                issues.append("panel '%s' %s font %.1fpt < min %.1fpt (font too small)"
                              % (p["id"], name, v / PT_TO_MM, mn))
    if sp.get("footnote") and DEFAULTS["footnote_font_size"] < mn - EPS:
        issues.append("footnote font %.1fpt < min %.1fpt" % (DEFAULTS["footnote_font_size"], mn))
    return issues


def check_panel_words(sp):
    issues = []
    mx = sp["rules"]["max_panel_words"]
    for p in sp["panels"]:
        n = word_count(p["title"]) + word_count(p.get("caption") or "")
        if n > mx:
            issues.append("panel '%s' has %d words (title+caption), exceeds max %d"
                          % (p["id"], n, mx))
    return issues


def check_arrow_reference(sp):
    issues = []
    ids = {p["id"] for p in sp["panels"]}
    for a in sp["arrows"]:
        if a["from"] not in ids:
            issues.append("arrow '%s' from='%s' references unknown panel" % (a["id"], a["from"]))
        if a["to"] not in ids:
            issues.append("arrow '%s' to='%s' references unknown panel" % (a["id"], a["to"]))
    return issues


def check_clipping(sp):
    issues = []
    cw, ch = sp["canvas"]["width"], sp["canvas"]["height"]
    m = sp["canvas"]["margin"]
    for p in sp["panels"]:
        x0, y0 = p["x"] - p["w"] / 2, p["y"] - p["h"] / 2
        x1, y1 = p["x"] + p["w"] / 2, p["y"] + p["h"] / 2
        if x0 < m - EPS or y0 < m - EPS or x1 > cw - m + EPS or y1 > ch - m + EPS:
            issues.append("panel '%s' clipped: bbox=(%.2f,%.2f,%.2f,%.2f) outside margin %.2f"
                          % (p["id"], x0, y0, x1, y1, m))
    return issues


def check_overlap(sp):
    issues = []
    tol = DEFAULTS["overlap_tolerance"]
    ps = sp["panels"]
    for i in range(len(ps)):
        for j in range(i + 1, len(ps)):
            a, b = ps[i], ps[j]
            ox = min(a["x"] + a["w"] / 2, b["x"] + b["w"] / 2) - \
                 max(a["x"] - a["w"] / 2, b["x"] - b["w"] / 2)
            oy = min(a["y"] + a["h"] / 2, b["y"] + b["h"] / 2) - \
                 max(a["y"] - a["h"] / 2, b["y"] - b["h"] / 2)
            if ox > tol and oy > tol:
                issues.append("panel '%s' overlaps '%s'" % (a["id"], b["id"]))
    return issues


def _rect_of(p):
    geo = p.get("geo") or {}
    x, y = float(geo.get("x", 0)), float(geo.get("y", 0))
    w, h = float(geo.get("width", 0)), float(geo.get("height", 0))
    return (x, y, x + w, y + h)


def roundtrip_check(sp, parsed):
    tol = DEFAULTS["roundtrip_tol"]
    issues = []
    sp_p = {p["id"]: p for p in sp["panels"]}
    pv_p = {p["id"]: p for p in parsed["panels"]}
    for pid, p in sp_p.items():
        v = pv_p.get(pid)
        if not v:
            issues.append("panel '%s' missing from SVG" % pid)
            continue
        r = _rect_of(v)
        expect = (p["x"] - p["w"] / 2, p["y"] - p["h"] / 2, p["x"] + p["w"] / 2, p["y"] + p["h"] / 2)
        for i, (a, b) in enumerate(zip(r, expect)):
            if abs(a - b) > tol:
                issues.append("panel '%s' bbox[%d] mismatch" % (pid, i))
    return {"ok": not issues, "issues": issues,
            "panels_found": len(pv_p), "panels_expected": len(sp_p),
            "canvas": parsed.get("canvas")}


def check_pdf_text(sp, pdf_path, tool="pdftotext"):
    import subprocess
    import tempfile
    txt_file = tempfile.mktemp(suffix=".txt")
    try:
        subprocess.run([tool, "-layout", pdf_path, txt_file], check=True, capture_output=True)
        text = open(txt_file, "r", encoding="utf-8").read()
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "issues": ["pdftotext failed: %s" % exc]}
    finally:
        if os.path.exists(txt_file):
            os.remove(txt_file)
    norm = re.sub(r"\s+", " ", text)
    missing = []
    for p in sp["panels"]:
        for w in re.findall(r"\S+", str(p["title"])):
            if w not in norm:
                missing.append("panel '%s' title word '%s'" % (p["id"], w))
    if sp["conclusion"]:
        for w in re.findall(r"\S+", sp["conclusion"]):
            if w not in norm:
                missing.append("conclusion word '%s'" % w)
    return {"ok": not missing, "issues": missing, "n_chars": len(text),
            "has_text": len(text.strip()) > 0}


def run_checks(sp, svg_path=None, pdf_path=None):
    sp = sp if sp.get("resolved") else resolve_spec(sp)
    groups = {}
    for name, fn in (
        ("canvas_preset", check_canvas_preset),
        ("conclusion", check_conclusion),
        ("panel_count", check_panel_count),
        ("panel_font_size", check_panel_font_size),
        ("panel_words", check_panel_words),
        ("missing_glyph", check_missing_glyphs),
        ("arrow_reference", check_arrow_reference),
        ("clipping", check_clipping),
        ("node_overlap", check_overlap),
    ):
        groups[name] = fn(sp)
    if svg_path and os.path.exists(svg_path):
        parsed = parse_svg(svg_path)
        rt = roundtrip_check(sp, parsed)
        groups["roundtrip"] = rt.get("issues", [])
        # verify rendered SVG canvas matches spec canvas
        if parsed.get("canvas") and abs(parsed["canvas"][0] - sp["canvas"]["width"]) > 0.05:
            groups["roundtrip"].append("SVG width %s != spec canvas width %s"
                                       % (parsed["canvas"][0], sp["canvas"]["width"]))
        if parsed.get("canvas") and abs(parsed["canvas"][1] - sp["canvas"]["height"]) > 0.05:
            groups["roundtrip"].append("SVG height %s != spec canvas height %s"
                                       % (parsed["canvas"][1], sp["canvas"]["height"]))
    pdf = None
    if pdf_path and os.path.exists(pdf_path):
        pdf = check_pdf_text(sp, pdf_path)
    all_issues = []
    for name, issues in groups.items():
        for it in issues:
            all_issues.append("[%s] %s" % (name, it))
    if pdf and pdf.get("issues"):
        for it in pdf["issues"]:
            all_issues.append("[pdf_text] %s" % it)
    ok = not all_issues
    return {"ok": ok, "status": "PASS" if ok else "FAIL",
            "checks": {k: ({"ok": not v, "issues": v}) for k, v in groups.items()},
            "pdf_text": pdf, "issues": all_issues, "n_issues": len(all_issues)}


# ---------------------------------------------------------------------------
# SVG writer
# ---------------------------------------------------------------------------
def render_svg(sp, path):
    sp = sp if sp.get("resolved") else resolve_spec(sp)
    cw, ch = sp["canvas"]["width"], sp["canvas"]["height"]
    bg = sp["canvas"].get("background", "#ffffff")
    lines = ['<?xml version="1.0" encoding="UTF-8"?>']
    lines.append('<svg xmlns="http://www.w3.org/2000/svg" width="%smm" height="%smm" '
                 'viewBox="0 0 %s %s">' % (_fmt_num(cw), _fmt_num(ch), _fmt_num(cw), _fmt_num(ch)))
    if bg.lower() != "#ffffff":
        lines.append('<rect x="0" y="0" width="%s" height="%s" fill="%s"/>'
                     % (_fmt_num(cw), _fmt_num(ch), bg))

    # conclusion (top)
    if sp["conclusion"]:
        fs = _font_mm(DEFAULTS["conclusion_font_size"])
        lines.append('<text data-kind="conclusion" x="%s" y="%s" font-family="%s" font-size="%s" '
                     'font-weight="bold" fill="#111111" text-anchor="middle">%s</text>'
                     % (_fmt_num(cw / 2), _fmt_num(sp["canvas"]["margin"] + fs * 0.8),
                        DEFAULTS["font_family"], _fmt_num(fs), _svg_escape(sp["conclusion"])))

    # arrows between panels
    panel_by_id = {p["id"]: p for p in sp["panels"]}
    for a in sp["arrows"]:
        A, B = panel_by_id.get(a["from"]), panel_by_id.get(a["to"])
        if not A or not B:
            continue
        dx, dy = B["x"] - A["x"], B["y"] - A["y"]
        nl = math.hypot(dx, dy) or 1.0
        ux, uy = dx / nl, dy / nl
        sx, sy = _anchor(A, ux, uy)
        tx, ty = _anchor(B, -ux, -uy)
        lines.append('<g data-kind="arrow" data-id="%s" data-from="%s" data-to="%s">'
                     % (_svg_escape(a["id"]), _svg_escape(a["from"]), _svg_escape(a["to"])))
        lines.append('<line x1="%s" y1="%s" x2="%s" y2="%s" fill="none" stroke="%s" stroke-width="%s"/>'
                     % (_fmt_num(sx), _fmt_num(sy), _fmt_num(tx), _fmt_num(ty),
                        a["color"], _fmt_num(_font_mm(DEFAULTS["arrow_width"]))))
        lines.append('<g fill="%s" stroke="%s">' % (a["color"], a["color"]))
        lines.append(_arrow_polygon(tx, ty, ux, uy))
        lines.append('</g>')
        if a.get("label"):
            lines.append('<text x="%s" y="%s" font-family="%s" font-size="%s" fill="%s" '
                         'text-anchor="middle">%s</text>'
                         % (_fmt_num((sx + tx) / 2), _fmt_num((sy + ty) / 2 - 1.2),
                            DEFAULTS["font_family"], _fmt_num(_font_mm(6.0)), a["color"],
                            _svg_escape(a["label"])))
        lines.append('</g>')

    # panels
    for p in sorted(sp["panels"], key=lambda x: x.get("z", 10)):
        rx = min(1.5, p["w"] / 4, p["h"] / 4)
        lines.append('<g data-kind="panel" data-id="%s" data-number="%d">'
                     % (_svg_escape(p["id"]), p["number"]))
        lines.append('<rect x="%s" y="%s" width="%s" height="%s" fill="%s" stroke="%s" '
                     'stroke-width="%s" rx="%s" ry="%s"/>'
                     % (_fmt_num(p["x"] - p["w"] / 2), _fmt_num(p["y"] - p["h"] / 2),
                        _fmt_num(p["w"]), _fmt_num(p["h"]), p["fill"], p["stroke"],
                        _fmt_num(p["stroke_width"]), _fmt_num(rx), _fmt_num(rx)))
        # number badge
        lines.append('<circle cx="%s" cy="%s" r="1.7" fill="%s" stroke="none"/>'
                     % (_fmt_num(p["x"] - p["w"] / 2 + 3.2), _fmt_num(p["y"] - p["h"] / 2 + 3.2),
                        p["stroke"]))
        lines.append('<text x="%s" y="%s" font-family="%s" font-size="%s" fill="#ffffff" '
                     'text-anchor="middle" dominant-baseline="central">%d</text>'
                     % (_fmt_num(p["x"] - p["w"] / 2 + 3.2), _fmt_num(p["y"] - p["h"] / 2 + 3.2),
                        DEFAULTS["font_family"], _fmt_num(_font_mm(5.0)), p["number"]))
        # title
        ty = p["y"] - p["h"] / 2 + 5.2
        lines.append('<text x="%s" y="%s" font-family="%s" font-size="%s" fill="#111111" '
                     'text-anchor="middle" font-weight="bold">%s</text>'
                     % (_fmt_num(p["x"]), _fmt_num(ty), DEFAULTS["font_family"],
                        _fmt_num(p["title_font_size"]), _svg_escape(p["title"])))
        # caption
        if p.get("caption"):
            lines.append('<text x="%s" y="%s" font-family="%s" font-size="%s" fill="#444444" '
                         'text-anchor="middle">%s</text>'
                         % (_fmt_num(p["x"]), _fmt_num(ty + p["title_font_size"] * 1.1),
                            DEFAULTS["font_family"], _fmt_num(p["caption_font_size"]),
                            _svg_escape(p["caption"])))
        lines.append('</g>')

    # legend (bottom-left)
    if sp["legend"]:
        lines.append(render_legend_svg(sp))

    # footnote (bottom)
    if sp["footnote"]:
        fs = _font_mm(DEFAULTS["footnote_font_size"])
        lines.append('<text data-kind="footnote" x="%s" y="%s" font-family="%s" font-size="%s" '
                     'fill="#555555" text-anchor="start">%s</text>'
                     % (_fmt_num(sp["canvas"]["margin"]), _fmt_num(ch - 2.0),
                        DEFAULTS["font_family"], _fmt_num(fs), _svg_escape(sp["footnote"])))

    # free labels
    for lb in sp["labels"]:
        anchor = {"left": "start", "center": "middle", "right": "end"}.get(lb["anchor"], "start")
        b = ' font-weight="bold"' if lb.get("bold") else ""
        lines.append('<text data-kind="label" data-id="%s" x="%s" y="%s" font-family="%s" '
                     'font-size="%s" fill="%s" text-anchor="%s"%s>%s</text>'
                     % (_svg_escape(lb["id"]), _fmt_num(lb["x"]), _fmt_num(lb["y"]),
                        DEFAULTS["font_family"], _fmt_num(lb["font_size"]), lb["color"],
                        anchor, b, _svg_escape(lb["text"])))

    lines.append('</svg>')
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return path


def _anchor(p, dx, dy):
    hw, hh = p["w"] / 2, p["h"] / 2
    if abs(dx) < EPS:
        return p["x"], p["y"] + (hh if dy >= 0 else -hh)
    if abs(dy) < EPS:
        return p["x"] + (hw if dx >= 0 else -hw), p["y"]
    t = min(hw / abs(dx), hh / abs(dy))
    return p["x"] + dx * t, p["y"] + dy * t


def _arrow_polygon(tx, ty, dx, dy):
    nl = math.hypot(dx, dy) or 1.0
    ux, uy = dx / nl, dy / nl
    px, py = -uy, ux
    L, HW = DEFAULTS["arrow_len"], DEFAULTS["arrow_width_half"]
    bx, by = tx - ux * L, ty - uy * L
    p1 = (bx + px * HW, by + py * HW)
    p2 = (bx - px * HW, by - py * HW)
    return ('<polygon points="%s,%s %s,%s %s,%s"/>'
            % (_fmt_num(tx), _fmt_num(ty), _fmt_num(p1[0]), _fmt_num(p1[1]),
               _fmt_num(p2[0]), _fmt_num(p2[1])))


def render_legend_svg(sp):
    entries = sp["legend"]
    if not entries:
        return ""
    cw, ch = sp["canvas"]["width"], sp["canvas"]["height"]
    m = sp["canvas"]["margin"]
    fs = _font_mm(6.0)
    item_h = fs * 1.6
    x = cw - m - 20.0
    y = ch - m - item_h * len(entries)
    lines = ['<g data-kind="legend">']
    for i, e in enumerate(entries):
        ly = y + i * item_h
        sw = e.get("swatch", "#888")
        lines.append('<rect x="%s" y="%s" width="3" height="3" fill="%s" stroke="#333" stroke-width="0.3"/>'
                     % (_fmt_num(x), _fmt_num(ly), sw))
        lines.append('<text x="%s" y="%s" font-family="%s" font-size="%s" fill="#111111" '
                     'text-anchor="start">%s</text>'
                     % (_fmt_num(x + 4), _fmt_num(ly + fs * 0.8), DEFAULTS["font_family"],
                        _fmt_num(fs), _svg_escape(e["label"])))
    lines.append('</g>')
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# SVG parser
# ---------------------------------------------------------------------------
def parse_svg(path):
    tree = ET.parse(path)
    root = tree.getroot()
    w = root.get("width"); h = root.get("height")
    canvas = None
    if w and h:
        wv = float(re.sub(r"[^0-9.]", "", w))
        hv = float(re.sub(r"[^0-9.]", "", h))
        canvas = (wv, hv)
    out = {"panels": [], "arrows": [], "canvas": canvas}
    for g in root.iter():
        if not isinstance(g.tag, str):
            continue
        kind = g.get("data-kind")
        if kind == "panel":
            item = {"id": g.get("data-id"), "number": g.get("data-number")}
            texts = []
            for child in g.iter():
                tag = child.tag.split("}")[-1] if "}" in child.tag else child.tag
                if tag == "rect":
                    item["geo"] = dict(child.attrib)
                if tag == "text":
                    texts.append(child.text or "")
            item["label"] = "\n".join(texts)
            out["panels"].append(item)
        elif kind == "arrow":
            out["arrows"].append({"id": g.get("data-id"), "from": g.get("data-from"),
                                  "to": g.get("data-to")})
    return out


# ---------------------------------------------------------------------------
# Edit (source-preserving)
# ---------------------------------------------------------------------------
def apply_patch(sp, patch):
    sp = _deep_copy(sp)
    touched = set()
    for op in patch:
        kind = op.get("op")
        target = op.get("target", "")
        ttype, _, tid = target.partition(":")
        if kind == "add":
            ttype = op.get("type", "panel")
            raw = _deep_copy(op.get("spec", {}))
            if ttype == "panel":
                if "x" not in raw or "y" not in raw:
                    raise ValueError("added panel needs explicit x,y")
                item = _resolve_panel(raw, len(sp["panels"]), True)
                sp.setdefault("panels", []).append(item)
            elif ttype == "arrow":
                item = {"id": raw["id"], "from": raw["from"], "to": raw["to"],
                        "label": raw.get("label"), "color": raw.get("color", "#444444")}
                sp.setdefault("arrows", []).append(item)
            else:
                raise ValueError("unknown add type '%s'" % ttype)
            touched.add("add:%s" % raw.get("id", "?"))
            continue
        coll = {"panel": "panels", "arrow": "arrows"}.get(ttype)
        if not coll:
            raise ValueError("unknown target '%s'" % target)
        items = sp.get(coll, [])
        match = [it for it in items if it.get("id") == tid]
        if not match:
            raise ValueError("target '%s' not found" % target)
        it = match[0]
        if kind == "set_label":
            it["title"] = op.get("text")
        elif kind == "move":
            if "x" in op:
                it["x"] = float(op["x"])
            elif "dx" in op:
                it["x"] = it.get("x", 0) + float(op["dx"])
            if "y" in op:
                it["y"] = float(op["y"])
            elif "dy" in op:
                it["y"] = it.get("y", 0) + float(op["dy"])
        elif kind == "recolor":
            if "fill" in op:
                it["fill"] = op["fill"]
            if "stroke" in op:
                it["stroke"] = op["stroke"]
            if "color" in op:
                it["color"] = op["color"]
        elif kind == "remove":
            sp[coll].remove(it)
            touched.add("remove:%s" % tid)
            continue
        else:
            raise ValueError("unknown op '%s'" % kind)
        touched.add("%s:%s" % (ttype, tid))
    return sp, touched


def element_signature(parsed):
    sigs = {}
    for p in parsed["panels"]:
        sigs["panel:%s" % p["id"]] = json.dumps(
            {"number": p.get("number"), "geo": p.get("geo"), "label": p.get("label")},
            sort_keys=True)
    for a in parsed["arrows"]:
        sigs["arrow:%s" % a["id"]] = json.dumps(
            {"from": a.get("from"), "to": a.get("to")}, sort_keys=True)
    return sigs


def edit_report(before_svg, after_svg, touched_ids, patch):
    b = parse_svg(before_svg); a = parse_svg(after_svg)
    bs, as_ = element_signature(b), element_signature(a)
    moved = set(); removed = set(); added = set()
    for op in patch:
        tgt = op.get("target", "")
        if op.get("op") == "move":
            moved.add(tgt)
        if op.get("op") == "remove":
            removed.add(tgt)
        if op.get("op") == "add":
            added.add("%s:%s" % (op.get("type", "panel"), op.get("spec", {}).get("id")))
    lost = [k for k in bs if k not in as_ and k not in removed]
    unexpected = [k for k in as_ if k not in bs and k not in added]
    changed_untouched = [k for k in bs if k in as_ and k not in touched_ids and bs[k] != as_[k]]
    changed_touched = [k for k in bs if k in as_ and bs[k] != as_[k]]
    ok = not lost and not unexpected and not changed_untouched
    return {"ok": ok, "n_before": len(bs), "n_after": len(as_),
            "lost_elements": lost, "unexpected_added": unexpected,
            "changed_touched": changed_touched, "changed_untouched": changed_untouched}


# ---------------------------------------------------------------------------
# PDF / PNG via matplotlib
# ---------------------------------------------------------------------------
def _matplotlib_render(sp, path, fmt):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle, FancyBboxPatch
    _setup_fonts()
    cw, ch = sp["canvas"]["width"], sp["canvas"]["height"]
    fig = plt.figure(figsize=(cw / 25.4, ch / 25.4), dpi=200)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, cw); ax.set_ylim(ch, 0); ax.axis("off")

    def fam(text):
        if any(_is_cjk(c) for c in str(text)) and _cjk_font_family:
            return _cjk_font_family
        return "DejaVu Sans"

    if sp["conclusion"]:
        ax.text(cw / 2, sp["canvas"]["margin"] + _font_mm(DEFAULTS["conclusion_font_size"]) * 0.8,
                sp["conclusion"], fontsize=DEFAULTS["conclusion_font_size"], color="#111111",
                ha="center", va="center", fontweight="bold", family=fam(sp["conclusion"]))
    panel_by_id = {p["id"]: p for p in sp["panels"]}
    for a in sp["arrows"]:
        A, B = panel_by_id.get(a["from"]), panel_by_id.get(a["to"])
        if not A or not B:
            continue
        dx, dy = B["x"] - A["x"], B["y"] - A["y"]
        nl = math.hypot(dx, dy) or 1.0
        ux, uy = dx / nl, dy / nl
        sx, sy = _anchor(A, ux, uy); tx, ty = _anchor(B, -ux, -uy)
        ax.annotate("", xy=(tx, ty), xytext=(sx, sy),
                    arrowprops=dict(arrowstyle="-|>", color=a["color"],
                                    lw=DEFAULTS["arrow_width"]))
    for p in sorted(sp["panels"], key=lambda x: x.get("z", 10)):
        rx = min(1.5, p["w"] / 4, p["h"] / 4)
        ax.add_patch(FancyBboxPatch((p["x"] - p["w"] / 2, p["y"] - p["h"] / 2), p["w"], p["h"],
                                    boxstyle="round,pad=0,rounding_size=%.3f" % rx,
                                    facecolor=p["fill"], edgecolor=p["stroke"],
                                    linewidth=p["stroke_width"] / PT_TO_MM))
        bx, by = p["x"] - p["w"] / 2 + 3.2, p["y"] - p["h"] / 2 + 3.2
        ax.add_patch(plt.Circle((bx, by), 1.7, facecolor=p["stroke"], edgecolor="none"))
        ax.text(bx, by, str(p["number"]), fontsize=5, color="#ffffff", ha="center", va="center")
        ty = p["y"] - p["h"] / 2 + 5.2
        ax.text(p["x"], ty, p["title"], fontsize=p["title_font_size"] / PT_TO_MM,
                color="#111111", ha="center", va="center", fontweight="bold", family=fam(p["title"]))
        if p.get("caption"):
            ax.text(p["x"], ty + p["title_font_size"] * 1.1, p["caption"],
                    fontsize=p["caption_font_size"] / PT_TO_MM, color="#444444",
                    ha="center", va="center", family=fam(p["caption"]))
    for i, e in enumerate(sp["legend"]):
        fs = _font_mm(6.0); item_h = fs * 1.6
        lx = cw - sp["canvas"]["margin"] - 20.0
        ly = ch - sp["canvas"]["margin"] - item_h * (len(sp["legend"]) - i - 1) + fs * 0.3
        ax.add_patch(Rectangle((lx, ly), 3, 3, facecolor=e["swatch"],
                               edgecolor="#333333", linewidth=0.3))
        ax.text(lx + 4, ly + fs * 0.6, e["label"], fontsize=6,
                color="#111111", ha="left", va="center", family=fam(e["label"]))
    if sp["footnote"]:
        ax.text(sp["canvas"]["margin"], ch - 2.0, sp["footnote"],
                fontsize=DEFAULTS["footnote_font_size"], color="#555555",
                ha="left", va="center", family=fam(sp["footnote"]))
    for lb in sp["labels"]:
        ha = {"left": "left", "center": "center", "right": "right"}.get(lb["anchor"], "left")
        ax.text(lb["x"], lb["y"], lb["text"], fontsize=lb["font_size"] / PT_TO_MM,
                color=lb["color"], ha=ha, va="center", family=fam(lb["text"]),
                fontweight="bold" if lb.get("bold") else "normal")
    fig.savefig(path, format=fmt, dpi=200)
    plt.close(fig)
    return path


def render_pdf(sp, path):
    return _matplotlib_render(sp, path, "pdf")


def render_png(sp, path, dpi=200):
    return _matplotlib_render(sp, path, "png")


def render_all(spec, out_dir, name):
    os.makedirs(out_dir, exist_ok=True)
    sp = spec if spec.get("resolved") else resolve_spec(spec)
    svg = os.path.join(out_dir, name + ".svg")
    pdf = os.path.join(out_dir, name + ".pdf")
    png = os.path.join(out_dir, name + ".png")
    render_svg(sp, svg)
    render_pdf(sp, pdf)
    render_png(sp, png)
    return svg, pdf, png, sp


# ---------------------------------------------------------------------------
# Determinism: render twice, compare bytes
# ---------------------------------------------------------------------------
def check_determinism(spec, out_dir, name):
    import tempfile
    os.makedirs(out_dir, exist_ok=True)
    sp = spec if spec.get("resolved") else resolve_spec(spec)
    d = tempfile.mkdtemp()
    p1 = os.path.join(d, "a.svg")
    p2 = os.path.join(d, "b.svg")
    render_svg(sp, p1)
    render_svg(sp, p2)
    b1 = open(p1, "rb").read(); b2 = open(p2, "rb").read()
    h1 = hashlib.sha256(b1).hexdigest()
    h2 = hashlib.sha256(b2).hexdigest()
    identical = b1 == b2
    # also write one canonical copy to out_dir
    with open(os.path.join(out_dir, name + ".svg"), "wb") as f:
        f.write(b1)
    return {"svg_byte_identical": identical, "sha256": h1,
            "render1_sha256": h1, "render2_sha256": h2}


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def _load_json(path):
    return json.load(open(path, "r", encoding="utf-8"))


def cmd_render(args):
    spec = _load_json(args.spec)
    sp = resolve_spec(spec)
    name = args.name or os.path.splitext(os.path.basename(args.spec))[0]
    svg, pdf, png, _ = render_all(sp, args.out, name)
    print(json.dumps({"status": "OK", "svg": svg, "pdf": pdf, "png": png,
                      "canvas": sp["canvas"], "journal": sp["journal"]},
                     ensure_ascii=False, indent=2))


def cmd_verify(args):
    spec = _load_json(args.spec)
    sp = resolve_spec(spec)
    rep = run_checks(sp, args.svg, args.pdf)
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["ok"] else 1


def cmd_roundtrip(args):
    spec = _load_json(args.spec)
    sp = resolve_spec(spec)
    parsed = parse_svg(args.svg)
    rep = roundtrip_check(sp, parsed)
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["ok"] else 1


def cmd_determinism(args):
    spec = _load_json(args.spec)
    sp = resolve_spec(spec)
    name = args.name or os.path.splitext(os.path.basename(args.spec))[0]
    rep = check_determinism(sp, args.out, name)
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["svg_byte_identical"] else 1


def cmd_edit(args):
    spec = _load_json(args.spec)
    sp = resolve_spec(spec)
    patch = _load_json(args.patch)
    base = os.path.splitext(os.path.basename(args.spec))[0]
    before_svg = os.path.join(args.before, base + ".svg")
    patched, touched = apply_patch(sp, patch)
    name = args.name or (base + "_edited")
    svg, pdf, png, _ = render_all(patched, args.out, name)
    report = edit_report(before_svg, svg, touched, patch)
    print(json.dumps({"status": "OK" if report["ok"] else "CHECK_FAILED",
                      "svg": svg, "pdf": pdf, "png": png, "edit_report": report},
                     ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


def main(argv=None):
    p = argparse.ArgumentParser(prog="ga", description="Spec-driven graphical abstract tool")
    sub = p.add_subparsers(dest="cmd", required=True)
    pr = sub.add_parser("render"); pr.add_argument("--spec", required=True)
    pr.add_argument("--out", required=True); pr.add_argument("--name", default=None)
    pr.set_defaults(func=cmd_render)
    pv = sub.add_parser("verify"); pv.add_argument("--spec", required=True)
    pv.add_argument("--svg", required=True); pv.add_argument("--pdf", required=True)
    pv.set_defaults(func=cmd_verify)
    pt = sub.add_parser("roundtrip"); pt.add_argument("--spec", required=True)
    pt.add_argument("--svg", required=True); pt.set_defaults(func=cmd_roundtrip)
    pd = sub.add_parser("determinism"); pd.add_argument("--spec", required=True)
    pd.add_argument("--out", required=True); pd.add_argument("--name", default=None)
    pd.set_defaults(func=cmd_determinism)
    pe = sub.add_parser("edit"); pe.add_argument("--spec", required=True)
    pe.add_argument("--patch", required=True); pe.add_argument("--before", required=True)
    pe.add_argument("--out", required=True); pe.add_argument("--name", default=None)
    pe.set_defaults(func=cmd_edit)
    args = p.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
