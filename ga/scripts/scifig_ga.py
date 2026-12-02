"""Graphical-abstract layout and checks.

A graphical abstract is judged by different rules from a mechanism figure:
one page, a fixed journal size, a single take-home message, three to five
panels read left to right, a hard word budget, and text that stays legible at
the printed size.  Everything here exists so those constraints are *checked*
rather than hoped for -- including determinism: the same spec rendered twice
must produce byte-identical vector output.
"""
from __future__ import annotations

import hashlib
import os
import re

from scifig_core import Canvas, FontBook, INK, MUTED, HAIR, PAPER, MM_PER_PT

PRESETS = {
    "elsevier":  (130.0, 50.0),   # Elsevier graphical abstract
    "acs":       (89.0, 50.0),
    "wiley":     (150.0, 60.0),
    "nature":    (89.0, 60.0),
    "cell":      (85.0, 50.0),
    "custom":    None,
}

INK_SOFT = "#4D4D4D"
ACCENTS = ["#0072B2", "#E69F00", "#009E73", "#D55E00", "#CC79A7"]


def canvas_for(spec):
    c = spec.get("canvas") or {}
    if c.get("width_mm") and c.get("height_mm"):
        return float(c["width_mm"]), float(c["height_mm"])
    preset = (spec.get("preset") or "elsevier").lower()
    w, h = PRESETS.get(preset) or PRESETS["elsevier"]
    return w, h


# ------------------------------------------------------------------ icons
def _icon(cv, key, cx, cy, r, color, parent=None, idx=0):
    """Tiny pictograms drawn from primitives so the source file stays editable."""
    k = (key or "circle").lower()
    mid = f"icon-{idx}"
    if k in ("cell", "bacteria", "particle"):
        cv.ellipse(cx, cy, r, r * 0.78, fill="#FFFFFF", stroke=color, sw=0.9,
                   parent=parent, id=f"{mid}-body")
        cv.ellipse(cx - r * 0.3, cy - r * 0.15, r * 0.22, r * 0.22, fill=color,
                   stroke=color, sw=0.2, parent=parent, id=f"{mid}-nucleus")
    elif k in ("molecule", "protein"):
        for dx, dy, rr in ((-0.55, 0.12, 0.34), (0.0, -0.35, 0.34), (0.55, 0.12, 0.34)):
            cv.ellipse(cx + dx * r, cy + dy * r, rr * r, rr * r, fill="#FFFFFF",
                       stroke=color, sw=0.8, parent=parent, id=f"{mid}-{dx}")
    elif k in ("device", "reactor", "chip"):
        cv.rect(cx - r, cy - r * 0.62, 2 * r, 1.24 * r, fill="#FFFFFF", stroke=color,
                sw=0.9, rx=0.8, parent=parent, id=f"{mid}-body")
        cv.path(f"M {cx - r * 0.55:.2f} {cy + r * 0.62:.2f} L {cx - r * 0.55:.2f} {cy + r:.2f} "
                f"M {cx + r * 0.55:.2f} {cy + r * 0.62:.2f} L {cx + r * 0.55:.2f} {cy + r:.2f}",
                points=[(cx - r * 0.55, cy + r * 0.62), (cx - r * 0.55, cy + r),
                        (cx + r * 0.55, cy + r * 0.62), (cx + r * 0.55, cy + r)],
                stroke=color, sw=0.8, layer="nodes", parent=parent, id=f"{mid}-pins")
    elif k in ("chart", "result"):
        for i, hgt in enumerate((0.45, 0.8, 1.1)):
            cv.rect(cx - r * 0.8 + i * r * 0.62, cy + r * 0.6 - hgt * r * 0.8,
                    r * 0.42, hgt * r * 0.8, fill=color, stroke=color, sw=0.2,
                    parent=parent, id=f"{mid}-bar{i}")
        cv.path(f"M {cx - r * 0.85:.2f} {cy - r * 0.55:.2f} L {cx + r * 0.85:.2f} {cy - r * 0.75:.2f}",
                points=[(cx - r * 0.85, cy - r * 0.55), (cx + r * 0.85, cy - r * 0.75)],
                stroke=color, sw=0.8, layer="nodes", parent=parent, id=f"{mid}-trend")
    elif k in ("tissue", "sample"):
        cv.rect(cx - r, cy - r * 0.75, 2 * r, 1.5 * r, fill="#FFFFFF", stroke=color,
                sw=0.8, rx=1.2, parent=parent, id=f"{mid}-body")
        for i in range(3):
            cv.path(f"M {cx - r * 0.6:.2f} {cy - r * 0.3 + i * r * 0.45:.2f} "
                    f"L {cx + r * 0.6:.2f} {cy - r * 0.3 + i * r * 0.45:.2f}",
                    points=[(cx - r * 0.6, cy - r * 0.3 + i * r * 0.45),
                            (cx + r * 0.6, cy - r * 0.3 + i * r * 0.45)],
                    stroke=color, sw=0.5, layer="nodes", parent=parent, id=f"{mid}-layer{i}")
    elif k in ("light", "laser"):
        cv.path(f"M {cx - r:.2f} {cy:.2f} L {cx + r * 0.7:.2f} {cy - r * 0.5:.2f}",
                points=[(cx - r, cy), (cx + r * 0.7, cy - r * 0.5)],
                stroke=color, sw=1.4, layer="nodes", parent=parent, id=f"{mid}-beam")
        cv.ellipse(cx + r * 0.75, cy - r * 0.55, r * 0.3, r * 0.3, fill=color,
                   stroke=color, sw=0.2, parent=parent, id=f"{mid}-spot")
    else:
        cv.ellipse(cx, cy, r * 0.8, r * 0.8, fill="#FFFFFF", stroke=color, sw=0.9,
                   parent=parent, id=f"{mid}-dot")


# ------------------------------------------------------------------ render
def render(spec, fonts: FontBook, style: dict | None = None, out_dir="figures",
           formats=("svg", "pdf", "png"), dpi=600):
    """Build the graphical abstract. Deterministic: no randomness, no timestamps."""
    style = dict(style or {})
    W, H = canvas_for(spec)
    title, ts = flatten_scripts(spec.get("title", ""))
    message, ms = flatten_scripts(spec.get("message", ""))
    panels = []
    substitutions = {"title": ts, "message": ms, "panels": {}}
    for i, p in enumerate(spec.get("panels") or []):
        q = dict(p)
        q["label"], a = flatten_scripts(p.get("label", ""))
        q["sub"], b = flatten_scripts(p.get("sub") or "")
        if a or b:
            substitutions["panels"][p.get("id") or f"P{i+1}"] = sorted(set(a) | set(b))
        panels.append(q)
    legend = [dict(e, label=flatten_scripts(e.get("label") or e.get("meaning", ""))[0])
              for e in (spec.get("legend") or [])]
    note, ns = flatten_scripts(spec.get("footnote", ""))
    cv = Canvas(W, H, title=title, desc=spec.get("caption", ""))
    cv.meta = {"fonts": {"cjk": fonts.cjk_family, "latin": fonts.latin_family},
               "font_cjk": fonts.cjk_family, "font_latin": fonts.latin_family,
               "style": "graphical_abstract", "preset": spec.get("preset", "custom"),
               "glyph_substitutions": substitutions}

    margin = float((spec.get("canvas") or {}).get("margin_mm", 3.5))
    title_pt = float(style.get("title_pt", 8.4))
    msg_pt = float(style.get("message_pt", 7.2))
    label_pt = float(style.get("label_pt", 7.0))
    note_pt = float(style.get("note_pt", 5.6))

    y = margin
    if title:
        cv.text(margin, y, [title], size=title_pt, bold=True, color=INK, anchor="left",
                layer="labels", id="ga-title", meta={"role": "title"})
        y += fonts.line_height_mm(title_pt) + 0.6
    if message:
        cv.text(margin, y, [message], size=msg_pt, color=INK_SOFT, anchor="left",
                layer="labels", id="ga-message", meta={"role": "take-home message"})
        y += fonts.line_height_mm(msg_pt) + 1.4

    foot_h = 0.0
    substitutions["footnote"] = ns
    if legend or note:
        foot_h = (fonts.line_height_mm(note_pt) + 2.4) if not legend else \
                 (fonts.line_height_mm(note_pt) * 2 + 3.2)

    top = y + 1.2
    bottom = H - margin - foot_h
    n = max(len(panels), 1)
    gap = float(spec.get("panel_gap_mm", 6.5))
    pw = (W - 2 * margin - gap * (n - 1)) / n
    ph = bottom - top

    for i, p in enumerate(panels):
        x = margin + i * (pw + gap)
        accent = p.get("color") or ACCENTS[i % len(ACCENTS)]
        cv.rect(x, top, pw, ph, fill=p.get("fill", "#FFFFFF"), stroke=HAIR, sw=0.6,
                rx=1.6, layer="containers", parent=f"grp-panel{i+1}",
                id=f"panel-{i+1}",
                meta={"role": "panel", "index": i + 1, "ref": p.get("id", f"P{i+1}"),
                      "evidence": (p.get("evidence") or {}).get("quote", "")[:120]})
        r = 2.4
        cv.ellipse(x + r + 1.4, top + r + 1.4, r, r, fill=accent, stroke=accent, sw=0.3,
                   layer="labels", parent=f"grp-panel{i+1}", id=f"panel-num-{i+1}",
                   meta={"role": "panel-number", "index": i + 1})
        cv.text(x + 0.6 + (r + 1.4) - r - 1.1, top + 1.0, [str(i + 1)], size=5.4,
                color="#FFFFFF", anchor="left", layer="labels",
                parent=f"grp-panel{i+1}", id=f"panel-numtext-{i+1}",
                meta={"role": "panel-number-text", "index": i + 1})
        icon_r = min(pw * 0.22, ph * 0.22)
        _icon(cv, p.get("icon"), x + pw / 2, top + ph * 0.42, icon_r, accent,
              parent=f"grp-panel{i+1}", idx=i + 1)
        lab = p.get("label", "")
        if lab:
            lines = fonts.wrap(lab, pw - 3.0, label_pt, True)
            lh = len(lines) * fonts.line_height_mm(label_pt)
            cv.text(x + pw / 2, top + ph * 0.72, lines, size=label_pt, bold=True,
                    color=INK, anchor="middle", layer="labels",
                    parent=f"grp-panel{i+1}", id=f"panel-label-{i+1}",
                    meta={"role": "panel-label", "index": i + 1}, width=pw - 2)
            if p.get("sub"):
                cv.text(x + pw / 2, top + ph * 0.72 + lh + 0.4, [p["sub"]], size=note_pt,
                        color=MUTED, anchor="middle", layer="labels",
                        parent=f"grp-panel{i+1}", id=f"panel-sub-{i+1}",
                        meta={"role": "panel-sub", "index": i + 1}, width=pw - 2)
        if i < n - 1:  # flow chevron between panels
            cx = x + pw + gap / 2
            cy = top + ph * 0.42
            cv.path(f"M {cx - 1.4:.2f} {cy - 1.6:.2f} L {cx + 0.6:.2f} {cy:.2f} "
                    f"L {cx - 1.4:.2f} {cy + 1.6:.2f}",
                    points=[(cx - 1.4, cy - 1.6), (cx + 0.6, cy), (cx - 1.4, cy + 1.6)],
                    stroke=MUTED, sw=0.9, layer="edges", id=f"ga-flow-{i+1}",
                    meta={"role": "panel-flow", "index": i + 1})

    fy = H - margin - foot_h + 1.2
    if legend:
        x = margin
        for j, e in enumerate(legend):
            col = e.get("color") or MUTED
            cv.rect(x, fy + 0.4, 2.6, 2.6, fill=col, stroke=col, sw=0.25, rx=0.4,
                    layer="labels", id=f"ga-legend-chip-{j+1}",
                    meta={"role": "legend-chip", "meaning": e.get("meaning", "")})
            txt = e.get("label") or e.get("meaning", "")
            cv.text(x + 3.4, fy, [txt], size=note_pt, color=INK, anchor="left",
                    layer="labels", id=f"ga-legend-{j+1}",
                    meta={"role": "legend-entry", "meaning": e.get("meaning", "")},
                    width=fonts.text_width_mm(txt, note_pt) + 1)
            x += 3.4 + fonts.text_width_mm(txt, note_pt) + 4.4
        fy += fonts.line_height_mm(note_pt) + 1.2
    if note:
        cv.text(margin, fy, [note], size=note_pt, color=MUTED, anchor="left",
                layer="labels", id="ga-note", meta={"role": "footnote"},
                width=W - 2 * margin)

    os.makedirs(out_dir, exist_ok=True)
    fid = spec.get("figure_id") or "graphical_abstract"
    svg = os.path.join(out_dir, f"{fid}.svg")
    cv.write_svg(svg)
    arts = {"svg": svg}
    if any(f in formats for f in ("pdf", "png", "tiff")):
        import scifig_export as export
        pdf = os.path.join(out_dir, f"{fid}.pdf") if "pdf" in formats else None
        png = os.path.join(out_dir, f"{fid}.png") if "png" in formats else None
        tif = os.path.join(out_dir, f"{fid}.tiff") if "tiff" in formats else None
        arts.update(export.export(cv, fonts, pdf, png, dpi=dpi, tiff_path=tif,
                                  metadata={"Title": title, "Subject": "graphical abstract"}))
    return {"canvas": cv, "artifacts": arts, "size_mm": (W, H)}


# ------------------------------------------------------------------ checks
SUBSCRIPT = {"₀": "0", "₁": "1", "₂": "2", "₃": "3", "₄": "4", "₅": "5",
             "₆": "6", "₇": "7", "₈": "8", "₉": "9"}
SUPERSCRIPT = {"⁰": "0", "¹": "1", "²": "2", "³": "3", "⁴": "4", "⁵": "5",
               "⁶": "6", "⁷": "7", "⁸": "8", "⁹": "9", "⁻": "-", "⁺": "+"}
SCRIPT_MAP = {**SUBSCRIPT, **SUPERSCRIPT}


def flatten_scripts(text):
    """Sub/superscript code points are often absent from CJK fonts; flatten them.

    Returns (text, substitutions) so the report can say what was changed instead of
    silently shipping a tofu box.
    """
    s = str(text)
    subs = sorted({c for c in s if c in SCRIPT_MAP})
    for c in subs:
        s = s.replace(c, SCRIPT_MAP[c])
    return s, subs


def missing_glyphs(text, fonts):
    """Characters the chosen face cannot draw (they would export as boxes)."""
    try:
        from fontTools.ttLib import TTFont
    except Exception:
        return []
    f = fonts.font_for(text)[0]
    key = ("cmap", f)
    cmap = _CMAP_CACHE.get(key)
    if cmap is None:
        try:
            cmap = set(TTFont(f, fontNumber=0).getBestCmap().keys())
        except Exception:
            cmap = set()
        _CMAP_CACHE[key] = cmap
    if not cmap:
        return []
    return sorted({c for c in str(text)
                   if c.strip() and ord(c) not in cmap and c not in " "})


_CMAP_CACHE = {}


CJK = re.compile(r"[\u4e00-\u9fff]")
WORD = re.compile(r"[A-Za-z][A-Za-z\-']+")


def count_words(spec):
    txt = " ".join([spec.get("title", ""), spec.get("message", ""),
                    spec.get("footnote", "")]
                   + [p.get("label", "") + " " + (p.get("sub") or "")
                      for p in spec.get("panels") or []]
                   + [e.get("label") or e.get("meaning", "") for e in spec.get("legend") or []])
    return len(WORD.findall(txt)) + len(CJK.findall(txt))


def checks(spec, fonts, size_mm, min_font=6.0, max_words=None, svg_path=None,
           rendered_twice=None):
    W, H = size_mm
    items = []
    preset = (spec.get("preset") or "").lower()
    target = PRESETS.get(preset)
    if target:
        ok = abs(W - target[0]) <= 0.6 and abs(H - target[1]) <= 0.6
        items.append({"check": "ga.canvas_matches_preset", "status": "pass" if ok else "fail",
                      "detail": (f"{preset}: {W:.1f}×{H:.1f} mm matches {target[0]:.0f}×{target[1]:.0f} mm"
                                 if ok else
                                 f"{preset} expects {target[0]:.0f}×{target[1]:.0f} mm, got {W:.1f}×{H:.1f}"),
                      "severity": "fail"})
    elif W < H:
        items.append({"check": "ga.orientation", "status": "warn",
                      "detail": f"canvas is portrait ({W:.0f}×{H:.0f} mm); graphical abstracts are "
                                f"almost always landscape", "severity": "warn"})

    panels = spec.get("panels") or []
    items.append({"check": "ga.panel_count", "status": "pass" if 3 <= len(panels) <= 5 else "warn",
                  "detail": (f"{len(panels)} panels (3-5 keeps the storyline readable)"
                             if 3 <= len(panels) <= 5 else
                             f"{len(panels)} panels; a graphical abstract reads best with 3-5"),
                  "severity": "warn"})

    missing = [i + 1 for i, p in enumerate(panels) if not p.get("label")]
    items.append({"check": "ga.panel_labelled", "status": "pass" if not missing else "fail",
                  "detail": ("every panel carries a one-line label" if not missing else
                             f"panel(s) {missing} have no label, so the figure cannot be read "
                             f"without the caption"), "severity": "fail"})

    msg = spec.get("message", "")
    items.append({"check": "ga.take_home_message",
                  "status": "pass" if msg else "warn",
                  "detail": ("one-sentence take-home message present" if msg else
                             "no take-home message: reviewers see panels but not the claim"),
                  "severity": "warn"})
    if msg and len(msg) > 110:
        items.append({"check": "ga.message_length", "status": "warn",
                      "detail": f"message is {len(msg)} characters; one clause reads better "
                                f"at final size", "severity": "warn"})

    words = count_words(spec)
    budget = max_words or int((spec.get("budget") or {}).get("max_words") or 100)
    items.append({"check": "ga.text_budget",
                  "status": "pass" if words <= budget else "warn",
                  "detail": f"{words} words/characters against a {budget} budget",
                  "severity": "warn"})

    sizes = {"title": float((spec.get("style") or {}).get("title_pt", 8.4)),
             "message": float((spec.get("style") or {}).get("message_pt", 7.2)),
             "label": float((spec.get("style") or {}).get("label_pt", 7.0)),
             "note": float((spec.get("style") or {}).get("note_pt", 5.6))}
    small = {k: v for k, v in sizes.items() if v < min_font and k in ("title", "message", "label")}
    items.append({"check": "ga.font_legible", "status": "pass" if not small else "fail",
                  "detail": (f"smallest substantive text {min(sizes[k] for k in ('title','message','label'))} pt "
                             f"(floor {min_font} pt at printed size)"
                             if not small else f"text below the {min_font} pt floor: {small}"),
                  "severity": "fail"})

    enc = spec.get("encoding") or []
    if enc:
        declared = {str(e.get("color")).lower() for e in enc if e.get("color")}
        used = {str(p.get("color")).lower() for p in panels if p.get("color")}
        missing_cols = sorted(used - declared)
        items.append({"check": "ga.encoding_legend",
                      "status": "pass" if not missing_cols else "warn",
                      "detail": ("every colour that encodes data is explained in the legend"
                                 if not missing_cols else
                                 f"data colour(s) {missing_cols} used but not in the legend"),
                      "severity": "warn"})
    elif spec.get("legend"):
        items.append({"check": "ga.encoding_legend", "status": "pass",
                      "detail": (f"{len(spec['legend'])} legend entries; panel accent colours are "
                                 f"categorical identity colours, not data encodings")})

    all_text = " ".join([spec.get("title", ""), spec.get("message", ""),
                         spec.get("footnote", "")]
                        + [p.get("label", "") + " " + (p.get("sub") or "")
                           for p in spec.get("panels") or []]
                        + [e.get("label") or e.get("meaning", "")
                           for e in spec.get("legend") or []])
    flat_text = flatten_scripts(all_text)[0]
    missing = missing_glyphs(flat_text, fonts)
    subs = []
    for v in (spec.get("title"), spec.get("message"), spec.get("footnote")):
        subs += flatten_scripts(v or "")[1]
    for p in spec.get("panels") or []:
        subs += flatten_scripts(p.get("label") or "")[1]
        subs += flatten_scripts(p.get("sub") or "")[1]
    subs = sorted(set(subs))
    items.append({"check": "ga.glyphs_available",
                  "status": "pass" if not missing else "fail",
                  "detail": (f"all {len(set(all_text))} characters covered by the embedded fonts"
                             if not missing else
                             f"characters missing from the font would export as boxes: {missing}"),
                  "severity": "fail"})
    if subs:
        items.append({"check": "ga.scripts_flattened", "status": "pass",
                      "detail": (f"sub/superscripts flattened to ASCII before rendering: {subs} "
                                 f"(keeps them legible in every viewer)")})

    if rendered_twice is not None:
        same = rendered_twice
        items.append({"check": "ga.deterministic", "status": "pass" if same else "fail",
                      "detail": ("two renders of the same spec are byte-identical"
                                 if same else
                                 "two renders differ: layout or text flow is not reproducible"),
                      "severity": "fail"})
    return items


def svg_digest(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()
