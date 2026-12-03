#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Spec-driven biological mechanism / pathway diagram generator, editor and verifier.

Used by the /skills/weekly-skill biological-mechanism-pathway Skill.

Driven by a structured JSON spec (not pasted bitmaps):

  * compartments: extracellular / membrane / cytoplasm / organelles (region or membrane band)
  * entities: gene/protein/molecule/complex with a symbol (name), species prefix, aliases
  * relations: activation / inhibition / phosphorylation / modification / ubiquitination /
               degradation / translocation / binding / cleavage, each with a distinct
               arrow-head marker and line style, self-explanatory legend
  * feedback loops are readable (polarity labelled)

Guarantees checked by `verify`:
  * relation_semantics    - activation/inhibition not drawn reversed vs its label
  * gene_italic           - every gene symbol is italic, every protein upright
  * alias_unification     - no alias collision, one canonical symbol per entity
  * species_prefix        - species prefix is a known code (or declared)
  * compartment_membership- entity lies inside its declared compartment
  * feedback_polarity     - relations in a loop carry a +/- polarity label
  * relation_reference / legend_consistency / clipping / overlap / SVG round-trip / PDF text

Canonical units: coordinates/sizes mm, fonts pt.
"""

import argparse
import json
import math
import os
import re
import sys
from collections import deque
from xml.etree import ElementTree as ET

PT_TO_MM = 25.4 / 72.0
EPS = 1e-6

RELATION_KINDS = {
    "activation":      {"marker": "arrow",       "style": "solid",  "label": "Activation"},
    "inhibition":      {"marker": "bar",         "style": "solid",  "label": "Inhibition"},
    "phosphorylation": {"marker": "P",           "style": "solid",  "label": "Phosphorylation"},
    "modification":    {"marker": "circle",      "style": "solid",  "label": "Modification"},
    "ubiquitination":  {"marker": "Ub",          "style": "solid",  "label": "Ubiquitination"},
    "degradation":     {"marker": "open_circle", "style": "dashed", "label": "Degradation"},
    "translocation":   {"marker": "arrow",       "style": "dashed", "label": "Translocation"},
    "binding":         {"marker": "circle",      "style": "solid",  "label": "Binding"},
    "cleavage":        {"marker": "cut",         "style": "solid",  "label": "Cleavage"},
}

ENTITY_TYPES = ("gene", "protein", "molecule", "complex", "process", "receptor")

SPECIES = {
    "Hs": "Homo sapiens", "Mm": "Mus musculus", "Rn": "Rattus norvegicus",
    "Sc": "Saccharomyces cerevisiae", "Sp": "Schizosaccharomyces pombe",
    "Ec": "Escherichia coli", "Dm": "Drosophila melanogaster", "Ce": "Caenorhabditis elegans",
    "At": "Arabidopsis thaliana", "Dr": "Danio rerio", "Xl": "Xenopus laevis",
}

ACTIVATION_WORDS = ("activ", "promot", "induc", "stimul", "upregul", "positiv", "enhanc", "phosphoryl")
INHIBITION_WORDS = ("inhibit", "suppress", "block", "repress", "downregul", "negativ", "antagon", "silenc", "attenuat")

DEFAULTS = {
    "canvas_margin": 5.0,
    "entity_shape": "rounded_box",
    "entity_fill": "#eef2f7",
    "entity_stroke": "#33475b",
    "entity_stroke_width": 1.0,   # pt
    "entity_font_size": 7.5,      # pt
    "comp_fill": "#f5f7fa",
    "comp_stroke": "#9aa5b1",
    "membrane_fill": "#fff3cd",
    "membrane_stroke": "#b58900",
    "relation_width": 1.1,        # pt
    "arrow_len": 3.0,             # mm
    "arrow_width": 1.7,           # mm
    "label_font_size": 8.0,       # pt
    "font_family": "DejaVu Sans, Noto Sans CJK SC, Noto Sans SC, sans-serif",
    "text_hpad": 2.0,             # mm
    "text_width_factor": 0.62,
    "roundtrip_tol": 0.05,        # mm
    "overlap_tolerance": 0.3,     # mm
}

SHAPES = ("box", "rounded_box", "ellipse", "circle", "pill", "diamond")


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


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------
def validate_spec(spec):
    errors = []
    if not isinstance(spec, dict):
        return ["spec must be a JSON object"]
    comps = spec.get("compartments") or []
    comp_ids = set()
    for i, c in enumerate(comps):
        if not isinstance(c, dict):
            errors.append("compartments[%d] not an object" % i)
            continue
        cid = c.get("id")
        if not cid:
            errors.append("compartments[%d] missing 'id'" % i)
            continue
        comp_ids.add(cid)
        if c.get("type") not in ("region", "membrane"):
            errors.append("compartment '%s' bad type '%s'" % (cid, c.get("type")))
    ents = spec.get("entities") or []
    ent_ids = set()
    for i, e in enumerate(ents):
        if not isinstance(e, dict):
            errors.append("entities[%d] not an object" % i)
            continue
        eid = e.get("id")
        if not eid or not isinstance(eid, str):
            errors.append("entities[%d] missing string 'id'" % i)
            continue
        if eid in ent_ids:
            errors.append("duplicate entity id '%s'" % eid)
        ent_ids.add(eid)
        if not e.get("name"):
            errors.append("entity '%s' missing 'name'" % eid)
        if e.get("type") not in ENTITY_TYPES:
            errors.append("entity '%s' bad type '%s'" % (eid, e.get("type")))
        if e.get("compartment") not in comp_ids:
            errors.append("entity '%s' compartment '%s' not declared"
                          % (eid, e.get("compartment")))
    for i, r in enumerate(spec.get("relations") or []):
        if not isinstance(r, dict):
            errors.append("relations[%d] not an object" % i)
            continue
        if not r.get("id"):
            errors.append("relations[%d] missing 'id'" % i)
        if r.get("kind") not in RELATION_KINDS:
            errors.append("relation '%s' bad kind '%s'" % (r.get("id"), r.get("kind")))
        for ep in ("from", "to"):
            if r.get(ep) not in ent_ids:
                errors.append("relation '%s' %s='%s' references unknown entity"
                              % (r.get("id"), ep, r.get(ep)))
    c = spec.get("canvas") or {}
    for k in ("width", "height"):
        if k not in c or not isinstance(c[k], (int, float)) or c[k] <= 0:
            errors.append("canvas.%s must be a positive number" % k)
    return errors


# ---------------------------------------------------------------------------
# Resolve
# ---------------------------------------------------------------------------
def _font_mm(pt):
    return pt * PT_TO_MM


def _resolve_compartment(c):
    r = {
        "id": c["id"], "label": c.get("label", c["id"]),
        "type": c.get("type", "region"),
        "x": float(c.get("x", 0)), "y": float(c.get("y", 0)),
        "w": float(c.get("w", 0)), "h": float(c.get("h", 0)),
        "fill": c.get("fill", DEFAULTS["comp_fill"] if c.get("type") != "membrane" else DEFAULTS["membrane_fill"]),
        "stroke": c.get("stroke", DEFAULTS["comp_stroke"] if c.get("type") != "membrane" else DEFAULTS["membrane_stroke"]),
    }
    return r


def _resolve_entity(e, explicit_xy):
    etype = e.get("type", "protein")
    italic = bool(e.get("italic")) if "italic" in e else (etype == "gene")
    r = {
        "id": e["id"], "name": e.get("name", e["id"]),
        "type": etype,
        "species": e.get("species"),
        "aliases": list(e.get("aliases") or []),
        "italic": italic,
        "shape": e.get("shape", DEFAULTS["entity_shape"]),
        "compartment": e.get("compartment"),
        "fill": e.get("fill", DEFAULTS["entity_fill"]),
        "stroke": e.get("stroke", DEFAULTS["entity_stroke"]),
        "stroke_width": _font_mm(e.get("stroke_width", DEFAULTS["entity_stroke_width"])),
        "font_size": _font_mm(e.get("font_size", DEFAULTS["entity_font_size"])),
        "z": e.get("z", 10),
    }
    fs_pt = e.get("font_size", DEFAULTS["entity_font_size"])
    w = text_width_mm(r["name"], fs_pt) + 2 * DEFAULTS["text_hpad"]
    h = _font_mm(fs_pt) * 1.4 + 2 * DEFAULTS["text_hpad"]
    if "w" in e:
        w = float(e["w"])
    if "h" in e:
        h = float(e["h"])
    r["w"], r["h"] = w, h
    if explicit_xy and "x" in e and "y" in e:
        r["x"], r["y"] = float(e["x"]), float(e["y"])
    else:
        r["x"], r["y"] = None, None
    return r


def resolve_spec(spec):
    errors = validate_spec(spec)
    if errors:
        raise ValueError("spec validation failed:\n - " + "\n - ".join(errors))
    c = spec.get("canvas") or {}
    canvas = {"width": float(c["width"]), "height": float(c["height"]),
              "margin": float(c.get("margin", DEFAULTS["canvas_margin"])),
              "background": c.get("background", "#ffffff")}
    comps = [_resolve_compartment(x) for x in spec.get("compartments") or []]
    ents = [_resolve_entity(x, True) for x in spec.get("entities") or []]
    if any(e["x"] is None for e in ents):
        _layout_entities(ents, comps, canvas)
    rels = []
    for r in spec.get("relations") or []:
        rels.append({
            "id": r["id"], "from": r["from"], "to": r["to"],
            "kind": r.get("kind", "activation"),
            "label": r.get("label"),
            "polarity": r.get("polarity"),
            "color": r.get("color", "#33475b"),
            "label_pos": float(r.get("label_pos", 0.5)),
        })
    labels = []
    for lb in spec.get("labels") or []:
        labels.append({"id": lb["id"], "text": lb.get("text", ""),
                       "x": float(lb.get("x", 0)), "y": float(lb.get("y", 0)),
                       "anchor": lb.get("anchor", "left"),
                       "font_size": _font_mm(lb.get("font_size", 8.0)),
                       "bold": bool(lb.get("bold", False)),
                       "italic": bool(lb.get("italic", False)),
                       "color": lb.get("color", "#111111")})
    return {"resolved": True, "schema_version": spec.get("schema_version", "4.0"),
            "meta": spec.get("meta") or {}, "canvas": canvas,
            "compartments": comps, "entities": ents, "relations": rels,
            "labels": labels, "legend": spec.get("legend")}


def _layout_entities(ents, comps, canvas):
    for e in ents:
        comp = next((c for c in comps if c["id"] == e.get("compartment")), None)
        if comp and comp["w"] > 0:
            e["x"] = comp["x"] + comp["w"] / 2
            e["y"] = comp["y"] + comp["h"] / 2
        else:
            e["x"] = canvas["width"] / 2
            e["y"] = canvas["height"] / 2


# ---------------------------------------------------------------------------
# Checks
# ---------------------------------------------------------------------------
def check_relation_semantics(sp):
    """activation/inhibition must not be drawn reversed relative to the label."""
    issues = []
    for r in sp["relations"]:
        lab = (r.get("label") or "").lower()
        if r["kind"] == "activation" and any(w in lab for w in INHIBITION_WORDS):
            issues.append("relation '%s' kind=activation but label '%s' says inhibition (drawn reversed)"
                          % (r["id"], r["label"]))
        if r["kind"] == "inhibition" and any(w in lab for w in ACTIVATION_WORDS):
            issues.append("relation '%s' kind=inhibition but label '%s' says activation (drawn reversed)"
                          % (r["id"], r["label"]))
    return issues


def check_gene_italic(sp):
    issues = []
    for e in sp["entities"]:
        if e["type"] == "gene" and not e["italic"]:
            issues.append("entity '%s' is type=gene but not italic (gene symbols must be italic)"
                          % e["id"])
        if e["type"] == "protein" and e["italic"]:
            issues.append("entity '%s' is type=protein but italic (protein symbols must be upright)"
                          % e["id"])
    return issues


def check_alias_unification(sp):
    issues = []
    alias_map = {}
    for e in sp["entities"]:
        for a in e["aliases"]:
            alias_map.setdefault(a, []).append(e["id"])
    for a, ids in alias_map.items():
        if len(ids) > 1:
            issues.append("alias '%s' used by multiple entities: %s (must map to one canonical symbol)"
                          % (a, ", ".join(ids)))
    # canonical name should not collide with another entity's alias
    names = {}
    for e in sp["entities"]:
        names.setdefault(e["name"].lower(), []).append(e["id"])
    for n, ids in names.items():
        if len(ids) > 1 and not any(e["name"].lower() == n for e in sp["entities"] if e["id"] in ids and len(e["aliases"])):
            issues.append("symbol '%s' used by multiple entities: %s" % (n, ", ".join(ids)))
    return issues


def check_species_prefix(sp):
    issues = []
    declared = set((sp.get("meta") or {}).get("declared_species") or [])
    for e in sp["entities"]:
        s = e.get("species")
        if s and s not in SPECIES and s not in declared:
            issues.append("entity '%s' species prefix '%s' unknown (declare in meta.declared_species)"
                          % (e["id"], s))
    return issues


def check_compartment_membership(sp):
    issues = []
    comps = {c["id"]: c for c in sp["compartments"]}
    for e in sp["entities"]:
        c = comps.get(e.get("compartment"))
        if not c or c["w"] <= 0 or c["h"] <= 0:
            continue
        x0, y0 = c["x"], c["y"]
        x1, y1 = c["x"] + c["w"], c["y"] + c["h"]
        if not (x0 - EPS <= e["x"] <= x1 + EPS and y0 - EPS <= e["y"] <= y1 + EPS):
            issues.append("entity '%s' lies outside its compartment '%s' (%.2f,%.2f not in %.2f..%.2f, %.2f..%.2f)"
                          % (e["id"], c["id"], e["x"], e["y"], x0, x1, y0, y1))
    return issues


def check_feedback_polarity(sp):
    """Every feedback loop (cycle in the relation graph) must carry a +/- polarity label
    on at least one of its relations, so the loop sign is readable."""
    issues = []
    adj = {}
    for r in sp["relations"]:
        adj.setdefault(r["from"], []).append(r["to"])
    nodes = {e["id"] for e in sp["entities"]}

    # Tarjan strongly-connected components
    index = {}
    low = {}
    stack = []
    on_stack = set()
    counter = [0]
    sccs = []

    def strongconnect(v):
        index[v] = low[v] = counter[0]
        counter[0] += 1
        stack.append(v)
        on_stack.add(v)
        for w in adj.get(v, []):
            if w not in index:
                strongconnect(w)
                low[v] = min(low[v], low[w])
            elif w in on_stack:
                low[v] = min(low[v], index[w])
        if low[v] == index[v]:
            comp = []
            while True:
                w = stack.pop()
                on_stack.discard(w)
                comp.append(w)
                if w == v:
                    break
            sccs.append(comp)

    for v in nodes:
        if v not in index:
            strongconnect(v)

    # a relation within an SCC is a feedback edge; polarity lives on the loop
    rels = sp["relations"]
    for comp in sccs:
        comp = set(comp)
        if len(comp) < 2:
            continue
        loop_rels = [r for r in rels if r["from"] in comp and r["to"] in comp]
        if loop_rels and not any(r.get("polarity") for r in loop_rels):
            issues.append("feedback loop %s lacks polarity (no relation carries 'positive'/'negative')"
                          % (" -> ".join(sorted(comp))))
    # self-loops
    for r in rels:
        if r["from"] == r["to"] and not r.get("polarity"):
            issues.append("self-loop relation '%s' (%s) lacks polarity" % (r["id"], r["from"]))
    return issues


def check_relation_reference(sp):
    issues = []
    ids = {e["id"] for e in sp["entities"]}
    for r in sp["relations"]:
        if r["from"] not in ids:
            issues.append("relation '%s' from='%s' references unknown entity" % (r["id"], r["from"]))
        if r["to"] not in ids:
            issues.append("relation '%s' to='%s' references unknown entity" % (r["id"], r["to"]))
    return issues


def _used_kinds(sp):
    out = []
    for r in sp["relations"]:
        if r["kind"] not in [u for u, _ in out]:
            out.append((r["kind"], r["color"]))
    return out


def effective_legend_entries(sp):
    lg = sp.get("legend") or {}
    entries = lg.get("entries")
    if entries is None:
        entries = [{"kind": k, "label": RELATION_KINDS[k]["label"], "color": col}
                   for k, col in _used_kinds(sp)]
    return entries, lg


def check_legend_consistency(sp):
    issues = []
    used = {r["kind"] for r in sp["relations"]}
    entries, _ = effective_legend_entries(sp)
    entry_kinds = {e.get("kind") for e in entries}
    for k in used:
        if k not in entry_kinds:
            issues.append("legend missing entry for relation kind '%s'" % k)
    for e in entries:
        k = e.get("kind")
        if k not in used:
            issues.append("legend entry '%s' (kind '%s') unused" % (e.get("label"), k))
    return issues


def check_clipping(sp):
    issues = []
    cw, ch = sp["canvas"]["width"], sp["canvas"]["height"]
    m = sp["canvas"]["margin"]
    for e in sp["entities"]:
        x0, y0 = e["x"] - e["w"] / 2, e["y"] - e["h"] / 2
        x1, y1 = e["x"] + e["w"] / 2, e["y"] + e["h"] / 2
        if x0 < m - EPS or y0 < m - EPS or x1 > cw - m + EPS or y1 > ch - m + EPS:
            issues.append("entity '%s' clipped: bbox=(%.2f,%.2f,%.2f,%.2f) outside margin %.2f"
                          % (e["id"], x0, y0, x1, y1, m))
    return issues


def check_overlap(sp):
    issues = []
    tol = DEFAULTS["overlap_tolerance"]
    es = sp["entities"]
    for i in range(len(es)):
        for j in range(i + 1, len(es)):
            a, b = es[i], es[j]
            ox = min(a["x"] + a["w"] / 2, b["x"] + b["w"] / 2) - \
                 max(a["x"] - a["w"] / 2, b["x"] - b["w"] / 2)
            oy = min(a["y"] + a["h"] / 2, b["y"] + b["h"] / 2) - \
                 max(a["y"] - a["h"] / 2, b["y"] - b["h"] / 2)
            if ox > tol and oy > tol:
                issues.append("entity '%s' overlaps '%s'" % (a["id"], b["id"]))
    return issues


# ---------------------------------------------------------------------------
# SVG writer
# ---------------------------------------------------------------------------
def _shape_attr(shape, x, y, w, h):
    if shape == "circle":
        return "circle", {"cx": x, "cy": y, "r": min(w, h) / 2}
    if shape == "ellipse":
        return "ellipse", {"cx": x, "cy": y, "rx": w / 2, "ry": h / 2}
    if shape == "pill":
        return "rect", {"x": x - w / 2, "y": y - h / 2, "width": w, "height": h,
                        "rx": h / 2, "ry": h / 2}
    if shape == "diamond":
        pts = [(x, y - h / 2), (x + w / 2, y), (x, y + h / 2), (x - w / 2, y)]
        return "polygon", {"points": " ".join("%.4f,%.4f" % p for p in pts)}
    if shape == "box":
        return "rect", {"x": x - w / 2, "y": y - h / 2, "width": w, "height": h}
    rx = min(1.5, w / 4, h / 4)
    return "rect", {"x": x - w / 2, "y": y - h / 2, "width": w, "height": h,
                    "rx": rx, "ry": rx}


def shape_anchor(cx, cy, w, h, shape, dx, dy):
    hw, hh = w / 2.0, h / 2.0
    if shape in ("circle", "ellipse"):
        rx = hw if shape == "ellipse" else min(hw, hh)
        ry = hh if shape == "ellipse" else min(hw, hh)
        denom = math.hypot(dx / rx, dy / ry)
        t = 1.0 / denom if denom > EPS else 0.0
        return cx + dx * t, cy + dy * t
    if abs(dx) < EPS:
        return cx, cy + (hh if dy >= 0 else -hh)
    if abs(dy) < EPS:
        return cx + (hw if dx >= 0 else -hw), cy
    t = min(hw / abs(dx), hh / abs(dy))
    return cx + dx * t, cy + dy * t


def _dasharray(style):
    return {"solid": None, "dashed": "2.5,1.5", "dotted": "0.6,1.2"}.get(style)


def _arrow_marker(tx, ty, dx, dy, marker, color):
    nl = math.hypot(dx, dy) or 1.0
    ux, uy = dx / nl, dy / nl
    px, py = -uy, ux
    L, HW = DEFAULTS["arrow_len"], DEFAULTS["arrow_width"]
    if marker == "bar":
        hw = L * 0.8
        return ('<line x1="%s" y1="%s" x2="%s" y2="%s" stroke="%s" stroke-width="0.7"/>'
                % (_fmt_num(tx + px * hw), _fmt_num(ty + py * hw),
                   _fmt_num(tx - px * hw), _fmt_num(ty - py * hw), color))
    if marker == "circle":
        return '<circle cx="%s" cy="%s" r="0.9" fill="%s" stroke="none"/>' % (_fmt_num(tx), _fmt_num(ty), color)
    if marker == "open_circle":
        return '<circle cx="%s" cy="%s" r="1.1" fill="none" stroke="%s" stroke-width="0.6"/>' % (_fmt_num(tx), _fmt_num(ty), color)
    if marker == "cut":
        return ('<line x1="%s" y1="%s" x2="%s" y2="%s" stroke="%s" stroke-width="0.6"/>'
                '<line x1="%s" y1="%s" x2="%s" y2="%s" stroke="%s" stroke-width="0.6"/>'
                % (_fmt_num(tx - 1), _fmt_num(ty - 1), _fmt_num(tx + 1), _fmt_num(ty + 1), color,
                   _fmt_num(tx - 1), _fmt_num(ty + 1), _fmt_num(tx + 1), _fmt_num(ty - 1), color))
    # arrow (default)
    bx, by = tx - ux * L, ty - uy * L
    p1 = (bx + px * HW, by + py * HW)
    p2 = (bx - px * HW, by - py * HW)
    out = ('<polygon points="%s,%s %s,%s %s,%s" fill="%s" stroke="none"/>'
           % (_fmt_num(tx), _fmt_num(ty), _fmt_num(p1[0]), _fmt_num(p1[1]),
              _fmt_num(p2[0]), _fmt_num(p2[1]), color))
    if marker == "P":
        out += '<text x="%s" y="%s" font-size="2.2" fill="%s" text-anchor="middle">P</text>' % (
            _fmt_num(tx - ux * L * 1.6), _fmt_num(ty - uy * L * 1.6), color)
    if marker == "Ub":
        out += '<text x="%s" y="%s" font-size="2.2" fill="%s" text-anchor="middle">Ub</text>' % (
            _fmt_num(tx - ux * L * 1.8), _fmt_num(ty - uy * L * 1.8), color)
    return out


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

    # compartments (background)
    for c in sp["compartments"]:
        if c["w"] <= 0 or c["h"] <= 0:
            continue
        lines.append('<g data-kind="compartment" data-id="%s" data-type="%s">'
                     % (_svg_escape(c["id"]), _svg_escape(c["type"])))
        lines.append('<rect x="%s" y="%s" width="%s" height="%s" fill="%s" stroke="%s" '
                     'stroke-width="0.4" fill-opacity="0.4"/>'
                     % (_fmt_num(c["x"]), _fmt_num(c["y"]), _fmt_num(c["w"]), _fmt_num(c["h"]),
                        c["fill"], c["stroke"]))
        if c["label"]:
            lines.append('<text x="%s" y="%s" font-family="%s" font-size="%s" fill="%s" '
                         'text-anchor="start">%s</text>'
                         % (_fmt_num(c["x"] + 1.5), _fmt_num(c["y"] + 2.5),
                            DEFAULTS["font_family"], _fmt_num(_font_mm(6.0)), c["stroke"],
                            _svg_escape(c["label"])))
        lines.append('</g>')

    entity_by_id = {e["id"]: e for e in sp["entities"]}

    # relations (under entities)
    for r in sp["relations"]:
        a, b = entity_by_id.get(r["from"]), entity_by_id.get(r["to"])
        if not a or not b:
            continue
        dx, dy = b["x"] - a["x"], b["y"] - a["y"]
        nl = math.hypot(dx, dy)
        if nl < EPS:
            continue
        ux, uy = dx / nl, dy / nl
        sx, sy = shape_anchor(a["x"], a["y"], a["w"], a["h"], a["shape"], ux, uy)
        tx, ty = shape_anchor(b["x"], b["y"], b["w"], b["h"], b["shape"], -ux, -uy)
        kinfo = RELATION_KINDS[r["kind"]]
        dash = _dasharray(kinfo["style"])
        dash_attr = (' stroke-dasharray="%s"' % dash) if dash else ""
        lines.append('<g data-kind="relation" data-id="%s" data-from="%s" data-to="%s" '
                     'data-relation-kind="%s">' % (_svg_escape(r["id"]),
                                                   _svg_escape(r["from"]), _svg_escape(r["to"]),
                                                   _svg_escape(r["kind"])))
        lines.append('<line x1="%s" y1="%s" x2="%s" y2="%s" fill="none" stroke="%s" '
                     'stroke-width="%s"%s/>'
                     % (_fmt_num(sx), _fmt_num(sy), _fmt_num(tx), _fmt_num(ty),
                        r["color"], _fmt_num(_font_mm(DEFAULTS["relation_width"])), dash_attr))
        lines.append('<g>%s</g>' % _arrow_marker(tx, ty, ux, uy, kinfo["marker"], r["color"]))
        if r.get("label"):
            lp = r["label_pos"]
            off = 2.6  # mm, perpendicular offset so parallel opposite edges don't collide
            lx = sx + (tx - sx) * lp - uy * off
            ly = sy + (ty - sy) * lp + ux * off + _font_mm(DEFAULTS["label_font_size"]) * 0.3
            lines.append('<text x="%s" y="%s" font-family="%s" font-size="%s" fill="%s" '
                         'text-anchor="middle">%s</text>'
                         % (_fmt_num(lx), _fmt_num(ly), DEFAULTS["font_family"],
                            _fmt_num(_font_mm(DEFAULTS["label_font_size"])), r["color"],
                            _svg_escape(r["label"])))
        if r.get("polarity"):
            lines.append('<text x="%s" y="%s" font-family="%s" font-size="%s" fill="%s" '
                         'text-anchor="middle" font-weight="bold">%s</text>'
                         % (_fmt_num(lx), _fmt_num(ly + 2.2), DEFAULTS["font_family"],
                            _fmt_num(_font_mm(6.0)), r["color"],
                            _svg_escape("+" if r["polarity"] == "positive" else "−")))
        lines.append('</g>')

    # entities
    for e in sorted(sp["entities"], key=lambda n: n.get("z", 10)):
        el, attrs = _shape_attr(e["shape"], e["x"], e["y"], e["w"], e["h"])
        attr_s = " ".join('%s="%s"' % (k, _fmt_num(v)) for k, v in attrs.items())
        ital = ' font-style="italic"' if e["italic"] else ""
        lines.append('<g data-kind="entity" data-id="%s" data-type="%s" data-italic="%s">'
                     % (_svg_escape(e["id"]), _svg_escape(e["type"]),
                        "true" if e["italic"] else "false"))
        lines.append('  <%s %s fill="%s" stroke="%s" stroke-width="%s"/>'
                     % (el, attr_s, e["fill"], e["stroke"], _fmt_num(e["stroke_width"])))
        name = e["name"]
        if e.get("species"):
            name = "%s-%s" % (e["species"], name)
        lines.append('<text x="%s" y="%s" font-family="%s" font-size="%s" fill="#111111" '
                     'text-anchor="middle" dominant-baseline="central"%s>%s</text>'
                     % (_fmt_num(e["x"]), _fmt_num(e["y"]), DEFAULTS["font_family"],
                        _fmt_num(e["font_size"]), ital, _svg_escape(name)))
        lines.append('</g>')

    # labels
    for lb in sp["labels"]:
        anchor = {"left": "start", "center": "middle", "right": "end"}.get(lb["anchor"], "start")
        b = ' font-weight="bold"' if lb.get("bold") else ""
        i = ' font-style="italic"' if lb.get("italic") else ""
        lines.append('<text data-kind="label" data-id="%s" x="%s" y="%s" font-family="%s" '
                     'font-size="%s" fill="%s" text-anchor="%s"%s%s>%s</text>'
                     % (_svg_escape(lb["id"]), _fmt_num(lb["x"]), _fmt_num(lb["y"]),
                        DEFAULTS["font_family"], _fmt_num(lb["font_size"]), lb["color"],
                        anchor, b, i, _svg_escape(lb["text"])))

    lines.append(render_legend_svg(sp))
    lines.append('</svg>')
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return path


def render_legend_svg(sp):
    entries, lg = effective_legend_entries(sp)
    if not entries:
        return ""
    cw, ch = sp["canvas"]["width"], sp["canvas"]["height"]
    fs = _font_mm(6.5)
    item_h = fs * 1.7
    x = lg.get("x"); y = lg.get("y")
    if x is None or y is None:
        x = cw - 6.0 - 26.0
        y = ch - 6.0 - item_h * len(entries)
    else:
        x, y = float(x), float(y)
    lines = ['<g data-kind="legend">']
    for i, e in enumerate(entries):
        ly = y + i * item_h
        k = e.get("kind", "activation")
        kinfo = RELATION_KINDS.get(k, RELATION_KINDS["activation"])
        color = e.get("color", "#33475b")
        dash = _dasharray(kinfo["style"])
        dash_attr = (' stroke-dasharray="%s"' % dash) if dash else ""
        lines.append('<line x1="%s" y1="%s" x2="%s" y2="%s" stroke="%s" stroke-width="1.1"%s/>'
                     % (_fmt_num(x), _fmt_num(ly + fs * 0.35), _fmt_num(x + 7),
                        _fmt_num(ly + fs * 0.35), color, dash_attr))
        lines.append(_arrow_marker(x + 7, ly + fs * 0.35, 1, 0, kinfo["marker"], color))
        lines.append('<text x="%s" y="%s" font-family="%s" font-size="%s" fill="#111111" '
                     'text-anchor="start">%s</text>'
                     % (_fmt_num(x + 10), _fmt_num(ly + fs * 0.6), DEFAULTS["font_family"],
                        _fmt_num(fs), _svg_escape(e.get("label", k))))
    lines.append('</g>')
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# SVG parser
# ---------------------------------------------------------------------------
def parse_svg(path):
    tree = ET.parse(path)
    root = tree.getroot()
    out = {"entities": [], "relations": [], "compartments": []}
    for g in root.iter():
        if not isinstance(g.tag, str):
            continue
        kind = g.get("data-kind")
        if kind == "entity":
            item = {"id": g.get("data-id"), "type": g.get("data-type"),
                    "italic": g.get("data-italic") == "true"}
            for child in g.iter():
                tag = child.tag.split("}")[-1] if "}" in child.tag else child.tag
                if tag in ("rect", "circle", "ellipse", "polygon"):
                    item["geo"] = dict(child.attrib)
            out["entities"].append(item)
        elif kind == "relation":
            item = {"id": g.get("data-id"), "from": g.get("data-from"),
                    "to": g.get("data-to"), "kind": g.get("data-relation-kind")}
            for child in list(g):
                if not isinstance(child.tag, str):
                    continue
                tag = child.tag.split("}")[-1] if "}" in child.tag else child.tag
                if tag == "line":
                    item["geo"] = dict(child.attrib)
                    break  # first direct child line = main path line (not marker)
            out["relations"].append(item)
        elif kind == "compartment":
            out["compartments"].append({"id": g.get("data-id"), "type": g.get("data-type")})
    return out


# ---------------------------------------------------------------------------
# Round-trip + PDF text
# ---------------------------------------------------------------------------
def _rect_of(e):
    geo = e.get("geo") or {}
    shape = e.get("shape")
    if shape == "circle":
        r = float(geo.get("r"))
        return (float(geo["cx"]) - r, float(geo["cy"]) - r, float(geo["cx"]) + r, float(geo["cy"]) + r)
    if shape == "ellipse":
        rx, ry = float(geo["rx"]), float(geo["ry"])
        return (float(geo["cx"]) - rx, float(geo["cy"]) - ry, float(geo["cx"]) + rx, float(geo["cy"]) + ry)
    if shape == "polygon":
        pts = [tuple(map(float, p.split(","))) for p in geo["points"].split()]
        xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
        return (min(xs), min(ys), max(xs), max(ys))
    x, y = float(geo.get("x", 0)), float(geo.get("y", 0))
    w, h = float(geo.get("width", 0)), float(geo.get("height", 0))
    return (x, y, x + w, y + h)


def roundtrip_check(sp, parsed):
    tol = DEFAULTS["roundtrip_tol"]
    issues = []
    sp_e = {e["id"]: e for e in sp["entities"]}
    pv_e = {e["id"]: e for e in parsed["entities"]}
    for eid, e in sp_e.items():
        p = pv_e.get(eid)
        if not p:
            issues.append("entity '%s' missing from SVG" % eid)
            continue
        if p.get("italic") != bool(e["italic"]):
            issues.append("entity '%s' italic mismatch in SVG (spec %s, svg %s)"
                          % (eid, e["italic"], p.get("italic")))
        r = _rect_of(p)
        expect = (e["x"] - e["w"] / 2, e["y"] - e["h"] / 2, e["x"] + e["w"] / 2, e["y"] + e["h"] / 2)
        for i, (a, b) in enumerate(zip(r, expect)):
            if abs(a - b) > tol:
                issues.append("entity '%s' bbox[%d] mismatch" % (eid, i))
    sp_r = {r["id"]: r for r in sp["relations"]}
    pv_r = {r["id"]: r for r in parsed["relations"]}
    for rid, r in sp_r.items():
        p = pv_r.get(rid)
        if not p:
            issues.append("relation '%s' missing from SVG" % rid)
            continue
        if (p.get("from"), p.get("to"), p.get("kind")) != (r["from"], r["to"], r["kind"]):
            issues.append("relation '%s' metadata mismatch (drawn kind differs from spec)" % rid)
    return {"ok": not issues, "issues": issues,
            "entities_found": len(pv_e), "entities_expected": len(sp_e),
            "relations_found": len(pv_r), "relations_expected": len(sp_r)}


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
    for e in sp["entities"]:
        name = "%s-%s" % (e["species"], e["name"]) if e.get("species") else e["name"]
        if name and name not in norm:
            missing.append("entity '%s' name '%s'" % (e["id"], name))
    return {"ok": not missing, "issues": missing, "n_chars": len(text),
            "has_text": len(text.strip()) > 0}


def run_checks(sp, svg_path=None, pdf_path=None):
    sp = sp if sp.get("resolved") else resolve_spec(sp)
    groups = {}
    for name, fn in (
        ("relation_semantics", check_relation_semantics),
        ("gene_italic", check_gene_italic),
        ("alias_unification", check_alias_unification),
        ("species_prefix", check_species_prefix),
        ("compartment_membership", check_compartment_membership),
        ("feedback_polarity", check_feedback_polarity),
        ("relation_reference", check_relation_reference),
        ("legend_consistency", check_legend_consistency),
        ("clipping", check_clipping),
        ("node_overlap", check_overlap),
    ):
        groups[name] = fn(sp)
    if svg_path and os.path.exists(svg_path):
        parsed = parse_svg(svg_path)
        groups["roundtrip"] = roundtrip_check(sp, parsed).get("issues", [])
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
# Edit
# ---------------------------------------------------------------------------
def apply_patch(sp, patch):
    sp = _deep_copy(sp)
    touched = set()
    for op in patch:
        kind = op.get("op")
        target = op.get("target", "")
        ttype, _, tid = target.partition(":")
        if kind == "add":
            ttype = op.get("type", "entity")
            raw = _deep_copy(op.get("spec", {}))
            if ttype == "entity":
                if "x" not in raw or "y" not in raw:
                    raise ValueError("added entity needs explicit x,y")
                item = _resolve_entity(raw, True)
                sp.setdefault("entities", []).append(item)
            elif ttype == "relation":
                item = {"id": raw["id"], "from": raw["from"], "to": raw["to"],
                        "kind": raw.get("kind", "activation"), "label": raw.get("label"),
                        "polarity": raw.get("polarity"), "color": raw.get("color", "#33475b"),
                        "label_pos": float(raw.get("label_pos", 0.5))}
                sp.setdefault("relations", []).append(item)
            else:
                raise ValueError("unknown add type '%s'" % ttype)
            touched.add("add:%s" % raw.get("id", "?"))
            continue
        coll = {"entity": "entities", "relation": "relations"}.get(ttype)
        if not coll:
            raise ValueError("unknown target '%s'" % target)
        items = sp.get(coll, [])
        match = [it for it in items if it.get("id") == tid]
        if not match:
            raise ValueError("target '%s' not found" % target)
        it = match[0]
        if kind == "set_label":
            it["name"] = op.get("text")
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
    for e in parsed["entities"]:
        sigs["entity:%s" % e["id"]] = json.dumps(
            {"geo": e.get("geo"), "italic": e.get("italic")}, sort_keys=True)
    for r in parsed["relations"]:
        sigs["relation:%s" % r["id"]] = json.dumps(
            {"from": r.get("from"), "to": r.get("to"), "kind": r.get("kind"),
             "geo": r.get("geo")}, sort_keys=True)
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
            added.add("%s:%s" % (op.get("type", "entity"), op.get("spec", {}).get("id")))
    edge_ends = {}
    for r in b["relations"]:
        edge_ends["relation:%s" % r["id"]] = (r.get("from"), r.get("to"))
    def touched(k):
        if k in touched_ids:
            return True
        if k in edge_ends:
            f, t = edge_ends[k]
            return ("entity:" + f) in moved or ("entity:" + t) in moved
        return False
    lost = [k for k in bs if k not in as_ and k not in removed]
    unexpected = [k for k in as_ if k not in bs and k not in added]
    changed_untouched = [k for k in bs if k in as_ and not touched(k) and bs[k] != as_[k]]
    changed_touched = [k for k in bs if k in as_ and bs[k] != as_[k]]
    ok = not lost and not unexpected and not changed_untouched
    return {"ok": ok, "n_before": len(bs), "n_after": len(as_),
            "lost_elements": lost, "unexpected_added": unexpected,
            "changed_touched": changed_touched, "changed_untouched": changed_untouched}


# ---------------------------------------------------------------------------
# PDF / PNG via matplotlib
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


def _matplotlib_render(sp, path, fmt):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle, FancyBboxPatch, Ellipse, Circle, Polygon
    _setup_fonts()
    cw, ch = sp["canvas"]["width"], sp["canvas"]["height"]
    fig = plt.figure(figsize=(cw / 25.4, ch / 25.4), dpi=200)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, cw); ax.set_ylim(ch, 0); ax.axis("off")

    def fam(t):
        if any(_is_cjk(c) for c in str(t)) and _cjk_font_family:
            return _cjk_font_family
        return "DejaVu Sans"

    for c in sp["compartments"]:
        if c["w"] <= 0 or c["h"] <= 0:
            continue
        ax.add_patch(Rectangle((c["x"], c["y"]), c["w"], c["h"], facecolor=c["fill"],
                               edgecolor=c["stroke"], linewidth=0.4, alpha=0.4))
        if c["label"]:
            ax.text(c["x"] + 1.5, c["y"] + 2.5, c["label"], fontsize=6, color=c["stroke"],
                    ha="left", va="top", family=fam(c["label"]))
    entity_by_id = {e["id"]: e for e in sp["entities"]}
    for r in sp["relations"]:
        a, b = entity_by_id.get(r["from"]), entity_by_id.get(r["to"])
        if not a or not b:
            continue
        dx, dy = b["x"] - a["x"], b["y"] - a["y"]
        nl = math.hypot(dx, dy) or 1.0
        ux, uy = dx / nl, dy / nl
        sx, sy = shape_anchor(a["x"], a["y"], a["w"], a["h"], a["shape"], ux, uy)
        tx, ty = shape_anchor(b["x"], b["y"], b["w"], b["h"], b["shape"], -ux, -uy)
        kinfo = RELATION_KINDS[r["kind"]]
        ls = {"solid": "-", "dashed": "--", "dotted": ":"}[kinfo["style"]]
        ax.plot([sx, tx], [sy, ty], color=r["color"], linewidth=DEFAULTS["relation_width"], linestyle=ls)
        marker = kinfo["marker"]
        if marker == "bar":
            px, py = -uy, ux
            hw = DEFAULTS["arrow_len"] * 0.8
            ax.plot([tx + px * hw, tx - px * hw], [ty + py * hw, ty - py * hw],
                    color=r["color"], linewidth=0.7)
        elif marker == "circle":
            ax.add_patch(Circle((tx, ty), 0.9, facecolor=r["color"], edgecolor="none"))
        elif marker == "open_circle":
            ax.add_patch(Circle((tx, ty), 1.1, fill=False, edgecolor=r["color"], linewidth=0.6))
        elif marker == "cut":
            ax.plot([tx - 1, tx + 1], [ty - 1, ty + 1], color=r["color"], linewidth=0.6)
            ax.plot([tx - 1, tx + 1], [ty + 1, ty - 1], color=r["color"], linewidth=0.6)
        else:
            px, py = -uy, ux
            L, HW = DEFAULTS["arrow_len"], DEFAULTS["arrow_width"]
            ax.add_patch(Polygon([(tx, ty), (tx - ux * L + px * HW, ty - uy * L + py * HW),
                                  (tx - ux * L - px * HW, ty - uy * L - py * HW)],
                                 closed=True, facecolor=r["color"]))
            if marker == "P":
                ax.text(tx - ux * L * 1.6, ty - uy * L * 1.6, "P", fontsize=4, color=r["color"],
                        ha="center", va="center")
            if marker == "Ub":
                ax.text(tx - ux * L * 1.8, ty - uy * L * 1.8, "Ub", fontsize=4, color=r["color"],
                        ha="center", va="center")
        if r.get("label"):
            lp = r["label_pos"]
            off = 2.6
            lx = sx + (tx - sx) * lp - uy * off
            ly = sy + (ty - sy) * lp + ux * off
            ax.text(lx, ly, r["label"], fontsize=DEFAULTS["label_font_size"], color=r["color"],
                    ha="center", va="center", family=fam(r["label"]))
            if r.get("polarity"):
                ax.text(lx, ly + 2.2, "+" if r["polarity"] == "positive" else "\u2212",
                        fontsize=6, color=r["color"], ha="center", va="center", fontweight="bold")
    for e in sorted(sp["entities"], key=lambda n: n.get("z", 10)):
        x, y, w, h = e["x"] - e["w"] / 2, e["y"] - e["h"] / 2, e["w"], e["h"]
        shp = e["shape"]
        if shp == "circle":
            p = Circle((e["x"], e["y"]), min(w, h) / 2, facecolor=e["fill"], edgecolor=e["stroke"],
                       linewidth=e["stroke_width"] / PT_TO_MM)
        elif shp == "ellipse":
            p = Ellipse((e["x"], e["y"]), w, h, facecolor=e["fill"], edgecolor=e["stroke"],
                        linewidth=e["stroke_width"] / PT_TO_MM)
        elif shp == "pill":
            p = FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0,rounding_size=%.3f" % (h / 2),
                               facecolor=e["fill"], edgecolor=e["stroke"],
                               linewidth=e["stroke_width"] / PT_TO_MM)
        elif shp == "box":
            p = Rectangle((x, y), w, h, facecolor=e["fill"], edgecolor=e["stroke"],
                          linewidth=e["stroke_width"] / PT_TO_MM)
        else:
            rx = min(1.5, w / 4, h / 4)
            p = FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0,rounding_size=%.3f" % rx,
                               facecolor=e["fill"], edgecolor=e["stroke"],
                               linewidth=e["stroke_width"] / PT_TO_MM)
        ax.add_patch(p)
        name = "%s-%s" % (e["species"], e["name"]) if e.get("species") else e["name"]
        ax.text(e["x"], e["y"], name, fontsize=e["font_size"] / PT_TO_MM, color="#111111",
                ha="center", va="center", style="italic" if e["italic"] else "normal",
                family=fam(name))
    for lb in sp["labels"]:
        ha = {"left": "left", "center": "center", "right": "right"}.get(lb["anchor"], "left")
        ax.text(lb["x"], lb["y"], lb["text"], fontsize=lb["font_size"] / PT_TO_MM,
                color=lb["color"], ha=ha, va="center", family=fam(lb["text"]),
                fontweight="bold" if lb.get("bold") else "normal",
                fontstyle="italic" if lb.get("italic") else "normal")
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
# CLI
# ---------------------------------------------------------------------------
def _load_json(path):
    return json.load(open(path, "r", encoding="utf-8"))


def cmd_render(args):
    spec = _load_json(args.spec)
    sp = resolve_spec(spec)
    name = args.name or os.path.splitext(os.path.basename(args.spec))[0]
    svg, pdf, png, _ = render_all(sp, args.out, name)
    print(json.dumps({"status": "OK", "svg": svg, "pdf": pdf, "png": png},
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
    p = argparse.ArgumentParser(prog="mechanism", description="Spec-driven biological mechanism/pathway tool")
    sub = p.add_subparsers(dest="cmd", required=True)
    pr = sub.add_parser("render"); pr.add_argument("--spec", required=True)
    pr.add_argument("--out", required=True); pr.add_argument("--name", default=None)
    pr.set_defaults(func=cmd_render)
    pv = sub.add_parser("verify"); pv.add_argument("--spec", required=True)
    pv.add_argument("--svg", required=True); pv.add_argument("--pdf", required=True)
    pv.set_defaults(func=cmd_verify)
    pt = sub.add_parser("roundtrip"); pt.add_argument("--spec", required=True)
    pt.add_argument("--svg", required=True); pt.set_defaults(func=cmd_roundtrip)
    pe = sub.add_parser("edit"); pe.add_argument("--spec", required=True)
    pe.add_argument("--patch", required=True); pe.add_argument("--before", required=True)
    pe.add_argument("--out", required=True); pe.add_argument("--name", default=None)
    pe.set_defaults(func=cmd_edit)
    args = p.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
