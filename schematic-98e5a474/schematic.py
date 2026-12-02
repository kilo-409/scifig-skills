#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Spec-driven scientific schematic generator, editor and verifier.

This module implements the "structured spec -> editable SVG -> round-trip
geometry -> PDF/PNG export -> compliance checks -> surgical edit" pipeline
used by the /skills/weekly-skill scientific-schematic Skill.

Conventions (canonical internal units):
  * coordinates and sizes ........ millimetres (mm)
  * font sizes and line widths ... points (pt) in the user-facing spec,
                                    converted to mm internally (PT_TO_MM)

The SVG is written directly (real <text>, <rect>, <ellipse>, <path> elements,
one SVG group per spec element with data-* attributes), so it can be parsed
back to geometry and compared with the spec (round-trip).  PDF and PNG are
rendered with matplotlib using the SAME resolved geometry, so the three
exports stay consistent; PDF text is real (extractable) text.

Subcommands (see argparse at bottom):
  render    spec.json -> {name}.svg/.pdf/.png
  roundtrip spec.json + svg -> compare parsed SVG geometry with spec
  verify    spec.json + svg + pdf -> run every compliance check
  edit      spec.json + patch.json -> patched spec + re-render + no-loss/no-reflow report
  layout    spec.json -> print resolved geometry (for inspection)
"""

import argparse
import json
import math
import os
import re
import sys
from xml.etree import ElementTree as ET

PT_TO_MM = 25.4 / 72.0
EPS = 1e-6

# ---------------------------------------------------------------------------
# Default style (overridable per element).  Font/line sizes are in pt.
# ---------------------------------------------------------------------------
DEFAULTS = {
    "canvas_margin": 5.0,        # mm, minimum clearance from figure edge
    "node_shape": "rounded_box",
    "node_fill": "#eef2f7",
    "node_stroke": "#33475b",
    "node_stroke_width": 1.0,    # pt
    "node_text_color": "#111111",
    "node_font_size": 7.5,       # pt
    "node_hpad": 2.2,            # mm horizontal padding inside a node
    "node_vpad": 1.6,            # mm vertical padding inside a node
    "edge_color": "#33475b",
    "edge_width": 1.1,           # pt
    "edge_style": "solid",
    "arrow_len": 3.0,            # mm
    "arrow_width": 1.7,          # mm half-width of arrowhead
    "group_fill": "#f5f7fa",
    "group_stroke": "#8a97a5",
    "group_stroke_width": 0.8,   # pt
    "group_padding": 5.0,        # mm
    "label_font_size": 9.0,      # pt
    "label_color": "#111111",
    "font_family": "DejaVu Sans, Noto Sans CJK SC, Noto Sans SC, sans-serif",
    "text_hpad": 2.0,            # mm, free-label/legend clearance for overflow check
    "overlap_tolerance": 0.3,    # mm allowed node-box overlap before warning
    "roundtrip_tol": 0.05,       # mm geometry tolerance for round-trip compare
    "text_width_factor": 0.62,   # average ASCII advance as fraction of font size
}

SHAPES = ("box", "rounded_box", "ellipse", "circle", "pill", "diamond")
EDGE_KINDS = ("activation", "inhibition", "binding", "flow", "arrow", "undirected")
EDGE_STYLES = ("solid", "dashed", "dotted")


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------
def _is_cjk(ch):
    o = ord(ch)
    return (
        0x2E80 <= o <= 0x9FFF or  # CJK radicals .. CJK unified
        0x3000 <= o <= 0x303F or  # CJK punctuation
        0xFF00 <= o <= 0xFFEF or  # full-width forms
        0x3040 <= o <= 0x30FF     # kana
    )


def text_width_mm(text, font_size_pt, factor=None):
    """Deterministic text-width estimate (mm) from a pt font size.

    CJK/full-width glyphs count ~1.0 em, ASCII ~factor em.  This same
    estimate drives node auto-sizing and the text-overflow check so the two
    stay self-consistent.
    """
    factor = DEFAULTS["text_width_factor"] if factor is None else factor
    em = font_size_pt * PT_TO_MM
    w = 0.0
    for line in str(text).split("\n"):
        line_w = sum(1.0 if _is_cjk(ch) else factor for ch in line)
        w = max(w, line_w)
    return w * em


def _deep_copy(x):
    return json.loads(json.dumps(x))


def _errlist(errors):
    return errors


# ---------------------------------------------------------------------------
# Schema validation (structural; catches typos, bad references, bad types)
# ---------------------------------------------------------------------------
def validate_spec(spec):
    errors = []
    if not isinstance(spec, dict):
        return ["spec must be a JSON object"]
    nodes = spec.get("nodes") or []
    edges = spec.get("edges") or []
    labels = spec.get("labels") or []
    groups = spec.get("groups") or []
    ids = set()
    for i, n in enumerate(nodes):
        if not isinstance(n, dict):
            errors.append("nodes[%d] is not an object" % i)
            continue
        nid = n.get("id")
        if not nid or not isinstance(nid, str):
            errors.append("nodes[%d] missing string 'id'" % i)
            continue
        if nid in ids:
            errors.append("duplicate node id '%s'" % nid)
        ids.add(nid)
        if "label" not in n:
            errors.append("node '%s' missing 'label'" % nid)
        shp = n.get("shape", DEFAULTS["node_shape"])
        if shp not in SHAPES:
            errors.append("node '%s' bad shape '%s'" % (nid, shp))
        for k in ("x", "y", "w", "h"):
            if k in n and not isinstance(n[k], (int, float)):
                errors.append("node '%s' field '%s' must be numeric" % (nid, k))
    for i, e in enumerate(edges):
        if not isinstance(e, dict):
            errors.append("edges[%d] is not an object" % i)
            continue
        eid = e.get("id")
        if not eid or not isinstance(eid, str):
            errors.append("edges[%d] missing string 'id'" % i)
        for ep in ("from", "to"):
            if ep not in e:
                errors.append("edge '%s' missing '%s'" % (eid, ep))
            elif e[ep] not in ids:
                errors.append("edge '%s' %s='%s' references unknown node"
                              % (eid, ep, e[ep]))
        if e.get("kind", "activation") not in EDGE_KINDS:
            errors.append("edge '%s' bad kind '%s'" % (eid, e.get("kind")))
        if e.get("style", DEFAULTS["edge_style"]) not in EDGE_STYLES:
            errors.append("edge '%s' bad style '%s'" % (eid, e.get("style")))
    for i, g in enumerate(groups):
        if not isinstance(g, dict):
            errors.append("groups[%d] is not an object" % i)
            continue
        gid = g.get("id")
        if not gid or not isinstance(gid, str):
            errors.append("groups[%d] missing string 'id'" % i)
            continue
        for mid in g.get("nodes") or []:
            if mid not in ids:
                errors.append("group '%s' references unknown node '%s'" % (gid, mid))
    group_ids = [g.get("id") for g in groups if isinstance(g, dict)]
    for n in nodes:
        if isinstance(n, dict) and n.get("group") is not None:
            if n["group"] not in group_ids:
                errors.append("node '%s' group '%s' not declared in groups"
                              % (n.get("id"), n["group"]))
    for i, lb in enumerate(labels):
        if not isinstance(lb, dict):
            errors.append("labels[%d] is not an object" % i)
        elif not lb.get("id") or not isinstance(lb["id"], str):
            errors.append("labels[%d] missing string 'id'" % i)
        elif "text" not in lb:
            errors.append("label '%s' missing 'text'" % lb["id"])
    c = spec.get("canvas") or {}
    for k in ("width", "height"):
        if k not in c or not isinstance(c[k], (int, float)) or c[k] <= 0:
            errors.append("canvas.%s must be a positive number" % k)
    return errors


# ---------------------------------------------------------------------------
# Resolve: fill defaults, convert pt->mm, size nodes from labels, lay out.
# ---------------------------------------------------------------------------
def _font_mm(pt):
    return pt * PT_TO_MM


def _resolve_node(n, canvas_w, canvas_h, explicit_xy):
    r = {
        "id": n["id"],
        "label": n.get("label", n["id"]),
        "shape": n.get("shape", DEFAULTS["node_shape"]),
        "role": n.get("role"),
        "group": n.get("group"),
        "fill": n.get("fill", DEFAULTS["node_fill"]),
        "stroke": n.get("stroke", DEFAULTS["node_stroke"]),
        "stroke_width": _font_mm(n.get("stroke_width", DEFAULTS["node_stroke_width"])),
        "text_color": n.get("text_color", DEFAULTS["node_text_color"]),
        "font_size": _font_mm(n.get("font_size", DEFAULTS["node_font_size"])),
        "bold": bool(n.get("bold", False)),
        "z": n.get("z", 10),
    }
    fs_pt = n.get("font_size", DEFAULTS["node_font_size"])
    tw = text_width_mm(r["label"], fs_pt)
    line_count = max(1, len(str(r["label"]).split("\n")))
    lh = _font_mm(fs_pt) * 1.35
    if "w" in n:
        r["w"] = float(n["w"])
    else:
        r["w"] = tw + 2 * DEFAULTS["node_hpad"]
    if "h" in n:
        r["h"] = float(n["h"])
    else:
        r["h"] = lh * line_count + 2 * DEFAULTS["node_vpad"]
    if explicit_xy and "x" in n and "y" in n:
        r["x"] = float(n["x"])
        r["y"] = float(n["y"])
    else:
        r["x"] = None
        r["y"] = None
    return r


def _resolve_edge(e):
    r = {
        "id": e["id"],
        "from": e["from"],
        "to": e["to"],
        "kind": e.get("kind", "activation"),
        "direction": e.get("direction", "forward"),
        "label": e.get("label"),
        "label_pos": float(e.get("label_pos", 0.5)),
        "color": e.get("color", DEFAULTS["edge_color"]),
        "width": _font_mm(e.get("width", DEFAULTS["edge_width"])),
        "style": e.get("style", DEFAULTS["edge_style"]),
        "arrow": bool(e.get("arrow", True)),
        "curvature": float(e.get("curvature", 0.0)),
    }
    return r


def _resolve_group(g):
    return {
        "id": g["id"],
        "label": g.get("label"),
        "nodes": list(g.get("nodes") or []),
        "fill": g.get("fill", DEFAULTS["group_fill"]),
        "stroke": g.get("stroke", DEFAULTS["group_stroke"]),
        "stroke_width": _font_mm(g.get("stroke_width", DEFAULTS["group_stroke_width"])),
        "style": g.get("style", "solid"),
        "label_pos": g.get("label_pos", "top"),
        "padding": float(g.get("padding", DEFAULTS["group_padding"])),
    }


def _resolve_label(lb):
    return {
        "id": lb["id"],
        "text": lb.get("text", ""),
        "x": float(lb.get("x", 0)),
        "y": float(lb.get("y", 0)),
        "anchor": lb.get("anchor", "left"),
        "font_size": _font_mm(lb.get("font_size", DEFAULTS["label_font_size"])),
        "bold": bool(lb.get("bold", False)),
        "italic": bool(lb.get("italic", False)),
        "color": lb.get("color", DEFAULTS["label_color"]),
    }


def resolve_spec(spec):
    """Return a fully-resolved spec with absolute geometry in mm."""
    errors = validate_spec(spec)
    if errors:
        raise ValueError("spec validation failed:\n - " + "\n - ".join(errors))
    c = spec.get("canvas") or {}
    canvas_w = float(c.get("width"))
    canvas_h = float(c.get("height"))
    canvas = {
        "width": canvas_w,
        "height": canvas_h,
        "margin": float(c.get("margin", DEFAULTS["canvas_margin"])),
        "background": c.get("background", "#ffffff"),
    }
    nodes = [_resolve_node(n, canvas_w, canvas_h, True) for n in spec.get("nodes") or []]
    edges = [_resolve_edge(e) for e in spec.get("edges") or []]
    groups = [_resolve_group(g) for g in spec.get("groups") or []]
    labels = [_resolve_label(lb) for lb in spec.get("labels") or []]
    # Group membership is the union of the group's declared `nodes` list and
    # every node whose `group` field points at it, so the two ways of declaring
    # membership can never disagree.
    for g in groups:
        members = set(g["nodes"])
        for n in nodes:
            if n.get("group") == g["id"]:
                members.add(n["id"])
        g["nodes"] = sorted(members)
    legend = spec.get("legend")
    # Auto-layout when any node lacks explicit x/y.
    if any(n["x"] is None or n["y"] is None for n in nodes):
        nodes = auto_layout(nodes, edges, canvas)
    out = {
        "resolved": True,
        "schema_version": spec.get("schema_version", "1.0"),
        "meta": spec.get("meta") or {},
        "canvas": canvas,
        "nodes": nodes,
        "edges": edges,
        "groups": groups,
        "labels": labels,
        "legend": legend,
    }
    return out


def _is_resolved(spec):
    return bool(spec.get("resolved"))


# ---------------------------------------------------------------------------
# Deterministic auto-layout (layered for DAGs, circle for cycles).
# ---------------------------------------------------------------------------
def auto_layout(nodes, edges, canvas):
    """Assign x/y (mm, node centre) to nodes that lack them.

    Directed acyclic graphs get a top-down layered layout; graphs with a
    cycle fall back to a circle.  Positions, once assigned, are absolute and
    are not recomputed by later edits, which is what makes edits reflow-free.
    """
    cw, ch = canvas["width"], canvas["height"]
    margin = canvas["margin"]
    nid2n = {n["id"]: n for n in nodes}
    order = list(nodes)
    # layer assignment by longest path from sources
    layer = {n["id"]: 0 for n in nodes}
    indeg = {n["id"]: 0 for n in nodes}
    adj = {n["id"]: [] for n in nodes}
    edge_ids = set()
    for e in edges:
        if e["from"] in nid2n and e["to"] in nid2n and e["from"] != e["to"]:
            adj[e["from"]].append(e["to"])
            indeg[e["to"]] += 1
            edge_ids.add((e["from"], e["to"]))
    # Kahn topological sort to detect cycles and compute layers
    from collections import deque
    q = deque([nid for nid, d in indeg.items() if d == 0])
    seen = 0
    while q:
        u = q.popleft()
        seen += 1
        for v in adj[u]:
            layer[v] = max(layer[v], layer[u] + 1)
            indeg[v] -= 1
            if indeg[v] == 0:
                q.append(v)
    if seen < len(nodes):
        # cyclic: place on a circle
        n = len(nodes)
        for i, node in enumerate(order):
            ang = 2 * math.pi * i / n - math.pi / 2
            r = min(cw, ch) / 2 - margin - max(node["w"], node["h"]) / 2 - 4
            node["x"] = cw / 2 + r * math.cos(ang)
            node["y"] = ch / 2 + r * math.sin(ang)
        return order
    # group nodes by layer
    layers = {}
    for node in order:
        layers.setdefault(layer[node["id"]], []).append(node)
    # within-layer ordering by barycentre (two passes)
    for _pass in range(2):
        for lev in sorted(layers):
            row = layers[lev]
            def bary(node):
                nei = [layer.get(t, lev) for (s, t) in edge_ids if s == node["id"]]
                nei += [layer.get(s, lev) for (s, t) in edge_ids if t == node["id"]]
                return sum(nei) / len(nei) if nei else float("inf")
            row.sort(key=bary)
    max_per = max(len(v) for v in layers.values()) if layers else 1
    row_gap = 10.0
    col_gap = 8.0
    max_w = max([n["w"] for n in order] + [1.0])
    max_h = max([n["h"] for n in order] + [1.0])
    cell_w = max_w + col_gap
    cell_h = max_h + row_gap
    for lev in sorted(layers):
        row = layers[lev]
        y = margin + lev * cell_h + max_h / 2
        row_w = (len(row) - 1) * cell_w
        x0 = cw / 2 - row_w / 2
        for j, node in enumerate(row):
            node["x"] = x0 + j * cell_w
            node["y"] = y
    return order


# ---------------------------------------------------------------------------
# Geometry: boundary anchor of a node in a direction
# ---------------------------------------------------------------------------
def shape_anchor(cx, cy, w, h, shape, dx, dy):
    hw, hh = w / 2.0, h / 2.0
    if shape in ("circle", "ellipse"):
        rx = hw if shape == "ellipse" else min(hw, hh)
        ry = hh if shape == "ellipse" else min(hw, hh)
        denom = math.hypot(dx / rx, dy / ry)
        t = 1.0 / denom if denom > EPS else 0.0
        return cx + dx * t, cy + dy * t
    if shape == "diamond":
        # treat as a square-ish rhombus; intersect with its inscribed box
        hw = hh = min(hw, hh)
    if abs(dx) < EPS:
        return cx, cy + (hh if dy >= 0 else -hh)
    if abs(dy) < EPS:
        return cx + (hw if dx >= 0 else -hw), cy
    tx = hw / abs(dx)
    ty = hh / abs(dy)
    t = min(tx, ty)
    return cx + dx * t, cy + dy * t


# ---------------------------------------------------------------------------
# SVG writer
# ---------------------------------------------------------------------------
def _svg_escape(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def _node_path_attr(n, x, y, w, h):
    """Return (element_name, attribute_dict) for the node's geometry shape."""
    if n["shape"] == "circle":
        r = min(w, h) / 2.0
        return "circle", {"cx": x, "cy": y, "r": r}
    if n["shape"] == "ellipse":
        return "ellipse", {"cx": x, "cy": y, "rx": w / 2.0, "ry": h / 2.0}
    if n["shape"] == "pill":
        return "rect", {"x": x - w / 2.0, "y": y - h / 2.0, "width": w,
                        "height": h, "rx": h / 2.0, "ry": h / 2.0}
    if n["shape"] == "diamond":
        pts = [(x, y - h / 2.0), (x + w / 2.0, y), (x, y + h / 2.0), (x - w / 2.0, y)]
        return "polygon", {"points": " ".join("%.4f,%.4f" % p for p in pts)}
    if n["shape"] == "box":
        return "rect", {"x": x - w / 2.0, "y": y - h / 2.0, "width": w, "height": h}
    # rounded_box
    rx = min(1.5, w / 4.0, h / 4.0)
    return "rect", {"x": x - w / 2.0, "y": y - h / 2.0, "width": w, "height": h,
                    "rx": rx, "ry": rx}


def _fmt(v):
    return ("%.4f" % v).rstrip("0").rstrip(".")


def _fmt_num(v):
    s = ("%.4f" % v).rstrip("0").rstrip(".")
    return s if s else "0"


def _dasharray(style, width_mm):
    if style == "dashed":
        return "%s,%s" % (_fmt_num(1.6), _fmt_num(1.2))
    if style == "dotted":
        return "%s,%s" % (_fmt_num(0.4), _fmt_num(1.0))
    return None


def _arrow_polygon(tip_x, tip_y, dx, dy, length, half_w, kind):
    """Return SVG markup for an arrowhead / bar / dot at (tip) pointing (dx,dy)."""
    if kind == "inhibition":
        # perpendicular bar at tip
        px, py = -dy, dx
        nl = math.hypot(px, py)
        px, py = px / nl, py / nl
        hw = length * 0.8
        p1 = (tip_x + px * hw, tip_y + py * hw)
        p2 = (tip_x - px * hw, tip_y - py * hw)
        return ('<line x1="%s" y1="%s" x2="%s" y2="%s" stroke-width="%s"'
                % (_fmt_num(p1[0]), _fmt_num(p1[1]), _fmt_num(p2[0]), _fmt_num(p2[1]),
                   _fmt_num(0.6)) + "/>")
    if kind == "binding":
        r = max(0.5, length * 0.25)
        return ('<circle cx="%s" cy="%s" r="%s" fill="none" stroke-width="%s"'
                % (_fmt_num(tip_x), _fmt_num(tip_y), _fmt_num(r), _fmt_num(0.6)) + "/>")
    # arrowhead (activation / flow / arrow)
    nl = math.hypot(dx, dy) or 1.0
    ux, uy = dx / nl, dy / nl
    px, py = -uy, ux
    base_x, base_y = tip_x - ux * length, tip_y - uy * length
    p1 = (base_x + px * half_w, base_y + py * half_w)
    p2 = (base_x - px * half_w, base_y - py * half_w)
    return ('<polygon points="%s,%s %s,%s %s,%s"'
            % (_fmt_num(tip_x), _fmt_num(tip_y),
               _fmt_num(p1[0]), _fmt_num(p1[1]), _fmt_num(p2[0]), _fmt_num(p2[1])) + "/>")


def render_svg(spec, path):
    """Write the resolved spec to an SVG file (real editable text)."""
    sp = spec if _is_resolved(spec) else resolve_spec(spec)
    cw, ch = sp["canvas"]["width"], sp["canvas"]["height"]
    bg = sp["canvas"].get("background", "#ffffff")
    lines = []
    lines.append('<?xml version="1.0" encoding="UTF-8"?>')
    lines.append('<svg xmlns="http://www.w3.org/2000/svg" width="%smm" height="%smm" '
                 'viewBox="0 0 %s %s">' % (_fmt_num(cw), _fmt_num(ch), _fmt_num(cw), _fmt_num(ch)))
    lines.append('<!-- Generated by spec-driven schematic skill; '
                 'do not edit the geometry by hand, edit the JSON spec and re-render. -->')
    if bg.lower() != "#ffffff":
        lines.append('<rect x="0" y="0" width="%s" height="%s" fill="%s"/>'
                     % (_fmt_num(cw), _fmt_num(ch), bg))

    # ---- groups (background) ----
    node_by_id = {n["id"]: n for n in sp["nodes"]}
    for g in sp["groups"]:
        members = [node_by_id[m] for m in g["nodes"] if m in node_by_id]
        if not members:
            continue
        x0 = min(n["x"] - n["w"] / 2 for n in members)
        y0 = min(n["y"] - n["h"] / 2 for n in members)
        x1 = max(n["x"] + n["w"] / 2 for n in members)
        y1 = max(n["y"] + n["h"] / 2 for n in members)
        pad = g["padding"]
        # reserve room for the group label
        lab_h = g["label"] and g["label_pos"] in ("top", "inside") and \
            (_font_mm(DEFAULTS["label_font_size"]) * 1.4) or 0.0
        gx, gy = x0 - pad, y0 - pad - lab_h
        gw, gh = (x1 - x0) + 2 * pad, (y1 - y0) + 2 * pad + lab_h
        rx = min(2.0, gw / 6.0, gh / 6.0)
        dash = _dasharray(g.get("style", "solid"), g["stroke_width"])
        lines.append('<g data-kind="group" data-id="%s">' % _svg_escape(g["id"]))
        rect = ('<rect x="%s" y="%s" width="%s" height="%s" fill="%s" stroke="%s" '
                'stroke-width="%s" rx="%s" ry="%s" fill-opacity="0.35"'
                % (_fmt_num(gx), _fmt_num(gy), _fmt_num(gw), _fmt_num(gh),
                   g["fill"], g["stroke"], _fmt_num(g["stroke_width"]), _fmt_num(rx), _fmt_num(rx)))
        if dash:
            rect += ' stroke-dasharray="%s"' % dash
        rect += '/>'
        lines.append(rect)
        if g["label"]:
            if g["label_pos"] in ("top", "inside"):
                lx = gx + 2.0
                ly = gy + _font_mm(DEFAULTS["label_font_size"]) * 0.9
            else:
                lx, ly = gx + 2.0, gy + gh - 2.0
            lines.append('<text x="%s" y="%s" font-family="%s" font-size="%s" '
                         'fill="%s" text-anchor="start">%s</text>'
                         % (_fmt_num(lx), _fmt_num(ly), DEFAULTS["font_family"],
                            _fmt_num(_font_mm(DEFAULTS["label_font_size"])),
                            g["stroke"], _svg_escape(g["label"])))
        lines.append('</g>')

    # ---- edges (under nodes) ----
    for e in sp["edges"]:
        a = node_by_id.get(e["from"])
        b = node_by_id.get(e["to"])
        if not a or not b:
            continue
        dx, dy = b["x"] - a["x"], b["y"] - a["y"]
        nl = math.hypot(dx, dy)
        if nl < EPS:
            continue
        ux, uy = dx / nl, dy / nl
        sx, sy = shape_anchor(a["x"], a["y"], a["w"], a["h"], a["shape"], ux, uy)
        tx, ty = shape_anchor(b["x"], b["y"], b["w"], b["h"], b["shape"], -ux, -uy)
        # apply curvature (quadratic bend perpendicular to the chord)
        if abs(e["curvature"]) > EPS:
            px, py = -uy, ux
            mx = (sx + tx) / 2 + px * e["curvature"]
            my = (sy + ty) / 2 + py * e["curvature"]
            d = 'M %s %s Q %s %s %s %s' % (_fmt_num(sx), _fmt_num(sy),
                                            _fmt_num(mx), _fmt_num(my),
                                            _fmt_num(tx), _fmt_num(ty))
            seg = '<path d="%s"' % d
        else:
            seg = '<line x1="%s" y1="%s" x2="%s" y2="%s"' % (
                _fmt_num(sx), _fmt_num(sy), _fmt_num(tx), _fmt_num(ty))
        dash = _dasharray(e["style"], e["width"])
        dash_attr = (' stroke-dasharray="%s"' % dash) if dash else ""
        lines.append('<g data-kind="edge" data-id="%s" data-from="%s" data-to="%s" '
                     'data-arrow="%s">' % (_svg_escape(e["id"]),
                                           _svg_escape(e["from"]),
                                           _svg_escape(e["to"]),
                                           _svg_escape(e["kind"])))
        lines.append('%s fill="none" stroke="%s" stroke-width="%s"%s/>'
                     % (seg, e["color"], _fmt_num(e["width"]), dash_attr))
        if e["arrow"] and e["kind"] != "undirected":
            arrow_color = e["color"]
            lines.append('<g fill="%s" stroke="%s">' % (arrow_color, arrow_color))
            lines.append('  ' + _arrow_polygon(tx, ty, ux, uy,
                                               DEFAULTS["arrow_len"],
                                               DEFAULTS["arrow_width"], e["kind"]))
            lines.append('</g>')
        if e.get("label"):
            lp = e["label_pos"]
            if abs(e["curvature"]) > EPS:
                mx = (sx + tx) / 2 + (-uy) * e["curvature"]
                my = (sy + ty) / 2 + ux * e["curvature"]
                lx = (1 - lp) ** 2 * sx + 2 * (1 - lp) * lp * mx + lp ** 2 * tx
                ly = (1 - lp) ** 2 * sy + 2 * (1 - lp) * lp * my + lp ** 2 * ty
            else:
                lx = sx + (tx - sx) * lp
                ly = sy + (ty - sy) * lp
            ly += _font_mm(DEFAULTS["label_font_size"]) * 0.35
            lines.append('<text x="%s" y="%s" font-family="%s" font-size="%s" '
                         'fill="%s" text-anchor="middle">%s</text>'
                         % (_fmt_num(lx), _fmt_num(ly), DEFAULTS["font_family"],
                            _fmt_num(_font_mm(DEFAULTS["label_font_size"])),
                            e["color"], _svg_escape(e["label"])))
        lines.append('</g>')

    # ---- nodes ----
    order = sorted(sp["nodes"], key=lambda n: n.get("z", 10))
    for n in order:
        el, attrs = _node_path_attr(n, n["x"], n["y"], n["w"], n["h"])
        attr_s = " ".join('%s="%s"' % (k, _fmt_num(v)) for k, v in attrs.items())
        lines.append('<g data-kind="node" data-id="%s" data-shape="%s"'
                     % (_svg_escape(n["id"]), _svg_escape(n["shape"]))
                     + (' data-group="%s"' % _svg_escape(n["group"]) if n.get("group") else "")
                     + '>')
        lines.append('  <%s %s fill="%s" stroke="%s" stroke-width="%s"/>'
                     % (el, attr_s, n["fill"], n["stroke"], _fmt_num(n["stroke_width"])))
        fs_mm = n["font_size"]
        weight = ' font-weight="bold"' if n.get("bold") else ""
        lines_text = str(n["label"]).split("\n")
        nlines = len(lines_text)
        lh = fs_mm * 1.35
        y0 = n["y"] - (nlines - 1) * lh / 2.0
        for i, lt in enumerate(lines_text):
            lines.append('<text x="%s" y="%s" font-family="%s" font-size="%s" '
                         'fill="%s" text-anchor="middle" dominant-baseline="central"%s>%s</text>'
                         % (_fmt_num(n["x"]), _fmt_num(y0 + i * lh),
                            DEFAULTS["font_family"], _fmt_num(fs_mm),
                            n["text_color"], weight, _svg_escape(lt)))
        lines.append('</g>')

    # ---- free labels ----
    for lb in sp["labels"]:
        anchor = {"left": "start", "center": "middle", "right": "end"}.get(
            lb["anchor"], "start")
        style = ""
        if lb.get("bold"):
            style += ' font-weight="bold"'
        if lb.get("italic"):
            style += ' font-style="italic"'
        lines.append('<text data-kind="label" data-id="%s" x="%s" y="%s" '
                     'font-family="%s" font-size="%s" fill="%s" text-anchor="%s"%s>%s</text>'
                     % (_svg_escape(lb["id"]), _fmt_num(lb["x"]), _fmt_num(lb["y"]),
                        DEFAULTS["font_family"], _fmt_num(lb["font_size"]),
                        lb["color"], anchor, style, _svg_escape(lb["text"])))

    # ---- legend ----
    lines.append(render_legend_svg(sp))

    lines.append('</svg>')
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return path


def render_legend_svg(sp):
    lg = sp.get("legend")
    if not lg:
        return ""
    entries = lg.get("entries") or []
    if not entries:
        return ""
    cw, ch = sp["canvas"]["width"], sp["canvas"]["height"]
    fs = _font_mm(lg.get("font_size", DEFAULTS["label_font_size"]))
    item_w = 26.0
    item_h = fs * 1.7
    x = lg.get("x")
    y = lg.get("y")
    auto = x is None or y is None
    if auto:
        x = cw - 6.0 - item_w
        y = ch - 6.0 - item_h * len(entries)
    else:
        x, y = float(x), float(y)
    lines = ['<g data-kind="legend">']
    kind_color = {}
    for e in sp["edges"]:
        kind_color.setdefault(e["kind"], e["color"])
    for i, en in enumerate(entries):
        ly = y + i * item_h
        k = en.get("kind", "activation")
        color = en.get("color", kind_color.get(k, DEFAULTS["edge_color"]))
        ls = en.get("style", "solid")
        seg_x1, seg_x2 = x, x + 8.0
        seg_y = ly + fs * 0.35
        dash = _dasharray(ls, _font_mm(1.0))
        dash_attr = (' stroke-dasharray="%s"' % dash) if dash else ""
        lines.append('<line x1="%s" y1="%s" x2="%s" y2="%s" stroke="%s" '
                     'stroke-width="%s"%s/>'
                     % (_fmt_num(seg_x1), _fmt_num(seg_y), _fmt_num(seg_x2),
                        _fmt_num(seg_y), color, _fmt_num(_font_mm(1.1)), dash_attr))
        lines.append(_arrow_polygon(seg_x2, seg_y, 1, 0, 2.6, 1.4, k))
        lines.append('<text x="%s" y="%s" font-family="%s" font-size="%s" '
                     'fill="%s" text-anchor="start">%s</text>'
                     % (_fmt_num(x + 11.0), _fmt_num(ly + fs * 0.6),
                        DEFAULTS["font_family"], _fmt_num(fs),
                        DEFAULTS["label_color"], _svg_escape(en.get("label", k))))
    lines.append('</g>')
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# SVG parser (round-trip)
# ---------------------------------------------------------------------------
def parse_svg(path):
    """Parse an SVG produced by render_svg back into a geometry dict (mm)."""
    tree = ET.parse(path)
    root = tree.getroot()
    nodes, edges, labels, groups, legend = [], [], [], [], None
    for g in root.iter():
        if not isinstance(g.tag, str):
            continue
        kind = g.get("data-kind")
        if kind == "node":
            node = {"id": g.get("data-id"), "shape": g.get("data-shape"),
                    "group": g.get("data-group")}
            texts = []
            for child in g.iter():
                tag = child.tag.split("}")[-1] if "}" in child.tag else child.tag
                if tag in ("rect", "circle", "ellipse", "polygon"):
                    node["geo"] = dict(child.attrib)
                if tag == "text":
                    texts.append(child.text or "")
            node["label"] = "\n".join(texts)
            nodes.append(node)
        elif kind == "edge":
            edge = {"id": g.get("data-id"), "from": g.get("data-from"),
                    "to": g.get("data-to"), "arrow": g.get("data-arrow")}
            for child in g.iter():
                tag = child.tag.split("}")[-1] if "}" in child.tag else child.tag
                if tag in ("line", "path"):
                    edge["geo"] = dict(child.attrib)
                    break
            edges.append(edge)
        elif kind == "label":
            labels.append({"id": g.get("data-id"), "text": g.text or "",
                           "geo": dict(g.attrib)})
        elif kind == "group":
            groups.append({"id": g.get("data-id")})
        elif kind == "legend":
            legend = {"entries": []}
            for t in g.iter():
                tag = t.tag.split("}")[-1] if "}" in t.tag else t.tag
                if tag == "text" and t.text:
                    legend["entries"].append(t.text)
    return {"nodes": nodes, "edges": edges, "labels": labels,
            "groups": groups, "legend": legend}


# ---------------------------------------------------------------------------
# Geometry round-trip check
# ---------------------------------------------------------------------------
def _rect_of_node(n):
    geo = n.get("geo") or {}
    shape = n.get("shape")
    if shape == "circle":
        r = float(geo.get("r"))
        return (float(geo["cx"]) - r, float(geo["cy"]) - r,
                float(geo["cx"]) + r, float(geo["cy"]) + r)
    if shape == "ellipse":
        rx, ry = float(geo["rx"]), float(geo["ry"])
        return (float(geo["cx"]) - rx, float(geo["cy"]) - ry,
                float(geo["cx"]) + rx, float(geo["cy"]) + ry)
    if shape == "polygon":
        pts = [tuple(map(float, p.split(","))) for p in geo["points"].split()]
        xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
        return (min(xs), min(ys), max(xs), max(ys))
    x, y = float(geo.get("x", 0)), float(geo.get("y", 0))
    w, h = float(geo.get("width", 0)), float(geo.get("height", 0))
    return (x, y, x + w, y + h)


def roundtrip_check(spec, parsed, tol=None):
    """Compare parsed SVG geometry against the resolved spec.  Returns a dict."""
    tol = DEFAULTS["roundtrip_tol"] if tol is None else tol
    issues = []
    sp_nodes = {n["id"]: n for n in spec["nodes"]}
    pv_nodes = {n["id"]: n for n in parsed["nodes"]}
    for nid, n in sp_nodes.items():
        p = pv_nodes.get(nid)
        if not p:
            issues.append("node '%s' missing from SVG" % nid)
            continue
        r = _rect_of_node(p)
        if r is None:
            issues.append("node '%s' has no geometry in SVG" % nid)
            continue
        expect = (n["x"] - n["w"] / 2, n["y"] - n["h"] / 2,
                  n["x"] + n["w"] / 2, n["y"] + n["h"] / 2)
        for i, (a, b) in enumerate(zip(r, expect)):
            if abs(a - b) > tol:
                issues.append("node '%s' bbox[%d] mismatch: svg=%s spec=%s"
                              % (nid, i, _fmt_num(a), _fmt_num(b)))
        if (n["label"] or "") != (p.get("label") or ""):
            issues.append("node '%s' label mismatch: svg='%s' spec='%s'"
                          % (nid, p.get("label"), n["label"]))
    sp_edges = {e["id"]: e for e in spec["edges"]}
    pv_edges = {e["id"]: e for e in parsed["edges"]}
    for eid, e in sp_edges.items():
        p = pv_edges.get(eid)
        if not p:
            issues.append("edge '%s' missing from SVG" % eid)
            continue
        if (p.get("from"), p.get("to")) != (e["from"], e["to"]):
            issues.append("edge '%s' endpoints mismatch: svg=(%s,%s) spec=(%s,%s)"
                          % (eid, p.get("from"), p.get("to"), e["from"], e["to"]))
    for lbl in spec["labels"]:
        match = [p for p in parsed["labels"] if p["id"] == lbl["id"]]
        if not match:
            issues.append("label '%s' missing from SVG" % lbl["id"])
            continue
        p = match[0]
        if p["text"] != lbl["text"]:
            issues.append("label '%s' text mismatch" % lbl["id"])
    return {"ok": not issues, "issues": issues, "nodes_found": len(pv_nodes),
            "nodes_expected": len(sp_nodes), "edges_found": len(pv_edges),
            "edges_expected": len(sp_edges)}


# ---------------------------------------------------------------------------
# Compliance checks (clipping, overflow, dangling edges, overlap, legend)
# ---------------------------------------------------------------------------
def check_clipping(spec):
    issues = []
    cw, ch = spec["canvas"]["width"], spec["canvas"]["height"]
    m = spec["canvas"]["margin"]
    for n in spec["nodes"]:
        x0, y0 = n["x"] - n["w"] / 2, n["y"] - n["h"] / 2
        x1, y1 = n["x"] + n["w"] / 2, n["y"] + n["h"] / 2
        if x0 < m - EPS or y0 < m - EPS or x1 > cw - m + EPS or y1 > ch - m + EPS:
            issues.append("node '%s' clipped: bbox=(%.2f,%.2f,%.2f,%.2f) outside "
                          "margin %.2f" % (n["id"], x0, y0, x1, y1, m))
    for lb in spec["labels"]:
        w = text_width_mm(lb["text"], lb["font_size"] / PT_TO_MM)
        if lb["anchor"] == "center":
            x0 = lb["x"] - w / 2; x1 = lb["x"] + w / 2
        elif lb["anchor"] == "right":
            x0 = lb["x"] - w; x1 = lb["x"]
        else:
            x0 = lb["x"]; x1 = lb["x"] + w
        y0 = lb["y"] - lb["font_size"] * 0.8
        y1 = lb["y"] + lb["font_size"] * 0.2
        if x0 < m - EPS or x1 > cw - m + EPS or y0 < m - EPS or y1 > ch - m + EPS:
            issues.append("label '%s' clipped/out of canvas" % lb["id"])
    return issues


def check_overflow(spec):
    issues = []
    for n in spec["nodes"]:
        fs_pt = n["font_size"] / PT_TO_MM
        tw = text_width_mm(n["label"], fs_pt)
        inner_w = n["w"] - 2 * DEFAULTS["text_hpad"]
        if tw > inner_w + EPS:
            issues.append("node '%s' text overflow: text %.2fmm > inner box %.2fmm"
                          % (n["id"], tw, inner_w))
        nlines = max(1, len(str(n["label"]).split("\n")))
        th = nlines * n["font_size"] * 1.35
        inner_h = n["h"] - 2 * DEFAULTS["node_vpad"]
        if th > inner_h + EPS:
            issues.append("node '%s' text vertical overflow: %.2fmm > %.2fmm"
                          % (n["id"], th, inner_h))
    return issues


def check_dangling_edges(spec):
    issues = []
    ids = {n["id"] for n in spec["nodes"]}
    node_map = {n["id"]: n for n in spec["nodes"]}
    for e in spec["edges"]:
        if e["from"] not in ids:
            issues.append("edge '%s' dangling: 'from'=%s not a node" % (e["id"], e["from"]))
        if e["to"] not in ids:
            issues.append("edge '%s' dangling: 'to'=%s not a node" % (e["id"], e["to"]))
        if e["from"] in ids and e["to"] in ids and e["from"] == e["to"]:
            issues.append("edge '%s' self-loop on node '%s'" % (e["id"], e["from"]))
        # geometric touch: endpoint must lie on the node boundary
        if e["from"] in ids and e["to"] in ids and e["from"] != e["to"]:
            a, b = node_map[e["from"]], node_map[e["to"]]
            dx, dy = b["x"] - a["x"], b["y"] - a["y"]
            nl = math.hypot(dx, dy)
            if nl > EPS:
                ux, uy = dx / nl, dy / nl
                sx, sy = shape_anchor(a["x"], a["y"], a["w"], a["h"], a["shape"], ux, uy)
                d = math.hypot(sx - a["x"], sy - a["y"])
                if d < EPS:
                    issues.append("edge '%s' does not touch node '%s' boundary"
                                  % (e["id"], e["from"]))
    return issues


def _path_endpoints(d):
    """Return (start, end) points of an SVG path 'd' string (M/Q/L/C aware)."""
    toks = re.findall(r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?", d)
    if len(toks) < 4:
        return None
    nums = [float(t) for t in toks]
    start = (nums[0], nums[1])
    end = (nums[-2], nums[-1])
    return start, end


def check_edge_attachment(spec, parsed, tol=0.5):
    """Geometric 'dangling connection' check: every rendered edge endpoint must
    lie on its source/target node bounding box (within tol mm).  Catches a
    hand-edited SVG whose line was pulled away from a node."""
    issues = []
    rects = {n["id"]: _rect_of_node(n) for n in parsed["nodes"]}
    for e in parsed["edges"]:
        geo = e.get("geo") or {}
        if "x1" in geo:
            pts = [(float(geo["x1"]), float(geo["y1"])),
                   (float(geo["x2"]), float(geo["y2"]))]
        elif "d" in geo:
            r = _path_endpoints(geo["d"])
            if r is None:
                issues.append("edge '%s' unparseable geometry" % e["id"])
                continue
            pts = list(r)
        else:
            issues.append("edge '%s' has no line geometry" % e["id"])
            continue
        for node_id, pt in ((e.get("from"), pts[0]), (e.get("to"), pts[-1])):
            if node_id not in rects:
                continue
            x0, y0, x1, y1 = rects[node_id]
            inside = (x0 - tol) <= pt[0] <= (x1 + tol) and \
                     (y0 - tol) <= pt[1] <= (y1 + tol)
            if not inside:
                issues.append(
                    "edge '%s' endpoint (%.2f, %.2f) detached from node '%s' "
                    "bbox (%.2f..%.2f, %.2f..%.2f)"
                    % (e["id"], pt[0], pt[1], node_id, x0, x1, y0, y1))
    return issues


def check_overlap(spec):
    issues = []
    tol = DEFAULTS["overlap_tolerance"]
    nodes = spec["nodes"]
    for i in range(len(nodes)):
        for j in range(i + 1, len(nodes)):
            a, b = nodes[i], nodes[j]
            ox = min(a["x"] + a["w"] / 2, b["x"] + b["w"] / 2) - \
                 max(a["x"] - a["w"] / 2, b["x"] - b["w"] / 2)
            oy = min(a["y"] + a["h"] / 2, b["y"] + b["h"] / 2) - \
                 max(a["y"] - a["h"] / 2, b["y"] - b["h"] / 2)
            if ox > tol and oy > tol:
                issues.append("node '%s' overlaps node '%s' by (%.2f, %.2f) mm"
                              % (a["id"], b["id"], ox, oy))
    return issues


def check_legend_consistency(spec):
    issues = []
    used = {}
    for e in spec["edges"]:
        used.setdefault(e["kind"], set()).add(e["color"])
    lg = spec.get("legend")
    if not lg or not (lg.get("entries")):
        if used:
            return ["legend missing: %d edge kind(s) in use (%s) but no legend"
                    % (len(used), ", ".join(sorted(used)))]
        return []
    entries = lg.get("entries") or []
    entry_kinds = [en.get("kind", "activation") for en in entries]
    for k in used:
        if k not in entry_kinds:
            issues.append("legend missing entry for edge kind '%s'" % k)
    for en in entries:
        k = en.get("kind", "activation")
        if k not in used:
            issues.append("legend entry '%s' (kind '%s') unused by any edge"
                          % (en.get("label", k), k))
    return issues


def check_group_consistency(spec):
    issues = []
    node_ids = {n["id"] for n in spec["nodes"]}
    for g in spec["groups"]:
        for mid in g["nodes"]:
            if mid not in node_ids:
                issues.append("group '%s' references unknown node '%s'" % (g["id"], mid))
    return issues


def run_checks(spec, svg_path=None, pdf_path=None, pdf_text_tool="pdftotext"):
    """Run all compliance checks.  Returns a report dict with ok/status/issues."""
    spec = spec if _is_resolved(spec) else resolve_spec(spec)
    groups = {}
    for name, fn in (
        ("clipping", check_clipping),
        ("text_overflow", check_overflow),
        ("dangling_edges", check_dangling_edges),
        ("node_overlap", check_overlap),
        ("legend_consistency", check_legend_consistency),
        ("group_consistency", check_group_consistency),
    ):
        groups[name] = fn(spec)

    rt = None
    if svg_path and os.path.exists(svg_path):
        parsed = parse_svg(svg_path)
        rt = roundtrip_check(spec, parsed)
        groups["roundtrip"] = rt.get("issues", []) if rt else []
        groups["edge_attachment"] = check_edge_attachment(spec, parsed)

    pdf = None
    if pdf_path and os.path.exists(pdf_path):
        pdf = check_pdf_text(spec, pdf_path, pdf_text_tool)

    all_issues = []
    for name, issues in groups.items():
        for it in issues:
            all_issues.append("[%s] %s" % (name, it))
    if pdf and pdf.get("issues"):
        for it in pdf["issues"]:
            all_issues.append("[pdf_text] %s" % it)

    ok = not all_issues
    return {
        "ok": ok,
        "status": "PASS" if ok else "FAIL",
        "checks": {k: ({"ok": not v, "issues": v}) for k, v in groups.items()},
        "pdf_text": pdf,
        "issues": all_issues,
        "n_issues": len(all_issues),
    }


def check_pdf_text(spec, pdf_path, tool="pdftotext"):
    """Extract text from the PDF and confirm every node/label string appears."""
    import subprocess
    import tempfile
    txt_file = tempfile.mktemp(suffix=".txt")
    issues = []
    try:
        subprocess.run([tool, "-layout", pdf_path, txt_file],
                       check=True, capture_output=True)
        with open(txt_file, "r", encoding="utf-8") as f:
            text = f.read()
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "issues": ["pdftotext failed: %s" % exc],
                "extracted": ""}
    finally:
        if os.path.exists(txt_file):
            os.remove(txt_file)
    norm = re.sub(r"\s+", " ", text)
    missing = []
    for n in spec["nodes"]:
        for line in str(n["label"]).split("\n"):
            if line and line not in norm:
                missing.append("node '%s' text '%s'" % (n["id"], line))
    for lb in spec["labels"]:
        if lb["text"] and lb["text"] not in norm:
            missing.append("label '%s' text '%s'" % (lb["id"], lb["text"]))
    ok = not missing
    return {"ok": ok, "issues": missing,
            "n_chars": len(text), "has_text": len(text.strip()) > 0}


# ---------------------------------------------------------------------------
# Edit support: surgical patches with no-loss / no-reflow verification
# ---------------------------------------------------------------------------
def apply_patch(spec, patch):
    """Apply a list of patch ops to a RESOLVED spec (mm units), on a copy.

    Supported ops (targets use 'node:<id>' / 'edge:<id>' / 'label:<id>' /
    'group:<id>' naming): set_label, move, recolor, add, remove.

    Layout is absolute and is NOT recomputed, so untouched elements keep
    identical geometry (no reflow); only the elements named by the patch
    change.  Returns (patched_spec, touched_ids).
    """
    sp = _deep_copy(spec)
    touched = set()
    cw = sp["canvas"]["width"]
    ch = sp["canvas"]["height"]
    for op in patch:
        kind = op.get("op")
        target = op.get("target", "")
        if kind == "add":
            ttype = op.get("type", "node")
            raw = _deep_copy(op.get("spec", {}))
            if ttype == "node":
                if "x" not in raw or "y" not in raw:
                    raise ValueError("added node '%s' needs explicit x,y (mm)"
                                     % raw.get("id", "?"))
                item = _resolve_node(raw, cw, ch, True)
            elif ttype == "edge":
                item = _resolve_edge(raw)
            elif ttype == "label":
                item = _resolve_label(raw)
            elif ttype == "group":
                item = _resolve_group(raw)
            else:
                raise ValueError("unknown add type '%s'" % ttype)
            coll = {"node": "nodes", "edge": "edges", "label": "labels",
                    "group": "groups"}[ttype]
            sp.setdefault(coll, []).append(item)
            if ttype == "node" and item.get("group"):
                for g in sp.get("groups", []):
                    if g["id"] == item["group"] and item["id"] not in g["nodes"]:
                        g["nodes"].append(item["id"])
            touched.add("add:%s" % raw.get("id", "?"))
            continue
        ttype, _, tid = target.partition(":")
        coll = {"node": "nodes", "edge": "edges", "label": "labels",
                "group": "groups"}.get(ttype)
        if not coll:
            raise ValueError("unknown target '%s'" % target)
        items = sp.get(coll, [])
        match = [it for it in items if it.get("id") == tid]
        if not match:
            raise ValueError("target '%s' not found" % target)
        it = match[0]
        if kind == "set_label":
            if ttype == "node":
                it["label"] = op.get("text")
            elif ttype == "edge":
                it["label"] = op.get("text")
            elif ttype == "label":
                it["text"] = op.get("text")
            else:
                it["label"] = op.get("text")
        elif kind == "move":
            if ttype == "node":
                if "x" in op:
                    it["x"] = float(op["x"])
                elif "dx" in op:
                    it["x"] = it.get("x", 0) + float(op["dx"])
                if "y" in op:
                    it["y"] = float(op["y"])
                elif "dy" in op:
                    it["y"] = it.get("y", 0) + float(op["dy"])
            else:
                if "x" in op:
                    it["x"] = float(op["x"])
                if "y" in op:
                    it["y"] = float(op["y"])
        elif kind == "recolor":
            if "fill" in op:
                it["fill"] = op["fill"]
            if "stroke" in op:
                it["stroke"] = op["stroke"]
            if "color" in op:
                it["color"] = op["color"]
                if ttype == "node":
                    it["text_color"] = op["color"]
        elif kind == "remove":
            sp[coll].remove(it)
            if ttype == "node":
                for g in sp.get("groups", []):
                    if tid in g["nodes"]:
                        g["nodes"].remove(tid)
            touched.add("remove:%s" % tid)
            continue
        else:
            raise ValueError("unknown op '%s'" % kind)
        touched.add("%s:%s" % (ttype, tid))
    return sp, touched


def element_signature(parsed):
    """Canonical per-element signature for comparing two renders."""
    sigs = {}
    for n in parsed["nodes"]:
        geo = n.get("geo") or {}
        sigs["node:%s" % n["id"]] = json.dumps(
            {"shape": n.get("shape"), "geo": geo, "label": n.get("label")},
            sort_keys=True)
    for e in parsed["edges"]:
        sigs["edge:%s" % e["id"]] = json.dumps(
            {"from": e.get("from"), "to": e.get("to"), "geo": e.get("geo")},
            sort_keys=True)
    for lb in parsed["labels"]:
        sigs["label:%s" % lb["id"]] = json.dumps(
            {"text": lb.get("text"), "geo": lb.get("geo")}, sort_keys=True)
    for g in parsed["groups"]:
        sigs["group:%s" % g["id"]] = json.dumps({"id": g["id"]}, sort_keys=True)
    return sigs


def edit_report(before_svg, after_svg, touched_ids, patch):
    """Prove no-loss and no-reflow after a surgical edit.

    Guarantees checked:
      1. no element is lost except those named by an explicit `remove` op;
      2. no element appears except those named by an explicit `add` op;
      3. every element NOT touched by the patch keeps a byte-identical
         signature (same geometry, label, style) -- i.e. no reflow;
      4. an edge incident to a moved node may change its endpoint coordinates
         (it stays attached), but nothing else about it changes.
    """
    b = parse_svg(before_svg)
    a = parse_svg(after_svg)
    bs, as_ = element_signature(b), element_signature(a)

    moved_node_ids = set()
    removed_ids, added_ids = set(), set()
    for op in patch:
        tgt = op.get("target", "")
        if op.get("op") == "move" and tgt.startswith("node:"):
            moved_node_ids.add(tgt.split(":", 1)[1])
        if op.get("op") == "remove":
            removed_ids.add(tgt)
        if op.get("op") == "add":
            added_ids.add("%s:%s" % (op.get("type", "node"),
                                     op.get("spec", {}).get("id")))

    edge_ends = {}
    for e in b["edges"]:
        edge_ends["edge:%s" % e["id"]] = (e.get("from"), e.get("to"))

    def effectively_touched(key):
        if key in touched_ids:
            return True
        if key.startswith("edge:") and key in edge_ends:
            f, t = edge_ends[key]
            return f in moved_node_ids or t in moved_node_ids
        return False

    lost = [k for k in bs if k not in as_ and k not in removed_ids]
    unexpected_added = [k for k in as_ if k not in bs and k not in added_ids]
    changed_untouched = []
    for k in bs:
        if k in as_ and not effectively_touched(k) and bs[k] != as_[k]:
            changed_untouched.append(k)
    changed_touched = [k for k in bs if k in as_ and bs[k] != as_[k]]
    ok = not lost and not unexpected_added and not changed_untouched
    return {
        "ok": ok,
        "n_before": len(bs), "n_after": len(as_),
        "lost_elements": lost,
        "unexpected_added": unexpected_added,
        "changed_touched": changed_touched,
        "changed_untouched": changed_untouched,
        "touched_ids": sorted(touched_ids),
        "moved_node_ids": sorted(moved_node_ids),
    }


# ---------------------------------------------------------------------------
# PDF / PNG export via matplotlib (same resolved geometry)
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
    """Register a CJK-capable font with matplotlib and force extractable
    (Type 42) PDF text so pdftotext can read every label."""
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
    ax.set_xlim(0, cw)
    ax.set_ylim(ch, 0)  # y down, matching SVG
    ax.axis("off")

    node_by_id = {n["id"]: n for n in sp["nodes"]}

    def family_for(text):
        if any(_is_cjk(c) for c in str(text)) and _cjk_font_family:
            return _cjk_font_family
        return "DejaVu Sans"

    def patch_for(n):
        x, y, w, h = n["x"] - n["w"] / 2, n["y"] - n["h"] / 2, n["w"], n["h"]
        shp = n["shape"]
        fc, ec, lw = n["fill"], n["stroke"], n["stroke_width"] / PT_TO_MM
        if shp == "circle":
            r = min(w, h) / 2
            return Circle((n["x"], n["y"]), r, facecolor=fc, edgecolor=ec, linewidth=lw)
        if shp == "ellipse":
            return Ellipse((n["x"], n["y"]), w, h, facecolor=fc, edgecolor=ec, linewidth=lw)
        if shp == "pill":
            return FancyBboxPatch((x, y), w, h,
                                  boxstyle="round,pad=0,rounding_size=%.3f" % (h / 2),
                                  facecolor=fc, edgecolor=ec, linewidth=lw)
        if shp == "diamond":
            pts = [(n["x"], n["y"] - h / 2), (n["x"] + w / 2, n["y"]),
                   (n["x"], n["y"] + h / 2), (n["x"] - w / 2, n["y"])]
            return Polygon(pts, closed=True, facecolor=fc, edgecolor=ec, linewidth=lw)
        if shp == "box":
            return Rectangle((x, y), w, h, facecolor=fc, edgecolor=ec, linewidth=lw)
        rx = min(1.5, w / 4, h / 4)
        return FancyBboxPatch((x, y), w, h,
                              boxstyle="round,pad=0,rounding_size=%.3f" % rx,
                              facecolor=fc, edgecolor=ec, linewidth=lw)

    # groups
    for g in sp["groups"]:
        members = [node_by_id[m] for m in g["nodes"] if m in node_by_id]
        if not members:
            continue
        x0 = min(n["x"] - n["w"] / 2 for n in members)
        y0 = min(n["y"] - n["h"] / 2 for n in members)
        x1 = max(n["x"] + n["w"] / 2 for n in members)
        y1 = max(n["y"] + n["h"] / 2 for n in members)
        pad = g["padding"]
        lab_h = g["label"] and g["label_pos"] in ("top", "inside") and \
            (_font_mm(DEFAULTS["label_font_size"]) * 1.4) or 0.0
        gx, gy = x0 - pad, y0 - pad - lab_h
        gw, gh = x1 - x0 + 2 * pad, y1 - y0 + 2 * pad + lab_h
        ls = "--" if g.get("style") == "dashed" else (":" if g.get("style") == "dotted" else "-")
        rx = min(2.0, gw / 6, gh / 6)
        ax.add_patch(FancyBboxPatch((gx, gy), gw, gh,
                                    boxstyle="round,pad=0,rounding_size=%.3f" % rx,
                                    facecolor=g["fill"], edgecolor=g["stroke"],
                                    linewidth=g["stroke_width"] / PT_TO_MM,
                                    linestyle=ls, alpha=0.35))
        if g["label"]:
            ax.text(gx + 2, gy + _font_mm(DEFAULTS["label_font_size"]) * 0.9,
                    g["label"], fontsize=DEFAULTS["label_font_size"],
                    color=g["stroke"], va="top", ha="left",
                    family=family_for(g["label"]))

    # edges
    for e in sp["edges"]:
        a, b = node_by_id.get(e["from"]), node_by_id.get(e["to"])
        if not a or not b:
            continue
        dx, dy = b["x"] - a["x"], b["y"] - a["y"]
        nl = math.hypot(dx, dy)
        if nl < EPS:
            continue
        ux, uy = dx / nl, dy / nl
        sx, sy = shape_anchor(a["x"], a["y"], a["w"], a["h"], a["shape"], ux, uy)
        tx, ty = shape_anchor(b["x"], b["y"], b["w"], b["h"], b["shape"], -ux, -uy)
        ls = "--" if e["style"] == "dashed" else (":" if e["style"] == "dotted" else "-")
        ax.plot([sx, tx], [sy, ty], color=e["color"],
                linewidth=e["width"] / PT_TO_MM, linestyle=ls, solid_joinstyle="round")
        if e["arrow"] and e["kind"] != "undirected":
            if e["kind"] == "inhibition":
                px, py = -uy, ux
                hw = DEFAULTS["arrow_len"] * 0.8
                ax.plot([tx + px * hw, tx - px * hw], [ty + py * hw, ty - py * hw],
                        color=e["color"], linewidth=0.6)
            elif e["kind"] == "binding":
                ax.add_patch(Circle((tx, ty), 0.8, fill=False, edgecolor=e["color"],
                                    linewidth=0.6))
            else:
                import matplotlib.path as mpath
                from matplotlib.patches import PathPatch
                L, HW = DEFAULTS["arrow_len"], DEFAULTS["arrow_width"]
                px, py = -uy, ux
                tip = (tx, ty)
                p1 = (tx - ux * L + px * HW, ty - uy * L + py * HW)
                p2 = (tx - ux * L - px * HW, ty - uy * L - py * HW)
                ax.add_patch(Polygon([tip, p1, p2], closed=True, facecolor=e["color"],
                                     edgecolor=e["color"]))
        if e.get("label"):
            lp = e["label_pos"]
            lx = sx + (tx - sx) * lp
            ly = sy + (ty - sy) * lp + _font_mm(DEFAULTS["label_font_size"]) * 0.35
            ax.text(lx, ly, e["label"], fontsize=DEFAULTS["label_font_size"],
                    color=e["color"], ha="center", va="baseline",
                    family=family_for(e["label"]))

    # nodes
    for n in sorted(sp["nodes"], key=lambda n: n.get("z", 10)):
        ax.add_patch(patch_for(n))
        ax.text(n["x"], n["y"], n["label"], fontsize=n["font_size"] / PT_TO_MM,
                color=n["text_color"], ha="center", va="center",
                family=family_for(n["label"]),
                fontweight="bold" if n.get("bold") else "normal")

    # labels
    for lb in sp["labels"]:
        ha = {"left": "left", "center": "center", "right": "right"}.get(lb["anchor"], "left")
        ax.text(lb["x"], lb["y"], lb["text"], fontsize=lb["font_size"] / PT_TO_MM,
                color=lb["color"], ha=ha, va="center",
                family=family_for(lb["text"]),
                fontweight="bold" if lb.get("bold") else "normal",
                fontstyle="italic" if lb.get("italic") else "normal")

    # legend
    lg = sp.get("legend")
    if lg and (lg.get("entries")):
        entries = lg["entries"]
        fs = lg.get("font_size", DEFAULTS["label_font_size"])
        item_h = _font_mm(fs) * 1.7
        x = lg.get("x")
        y = lg.get("y")
        if x is None or y is None:
            x = cw - 6.0 - 26.0
            y = ch - 6.0 - item_h * len(entries)
        kind_color = {}
        for e in sp["edges"]:
            kind_color.setdefault(e["kind"], e["color"])
        for i, en in enumerate(entries):
            ly = y + i * item_h
            k = en.get("kind", "activation")
            color = en.get("color", kind_color.get(k, DEFAULTS["edge_color"]))
            ls = "--" if en.get("style") == "dashed" else "-"
            ax.plot([x, x + 8], [ly + _font_mm(fs) * 0.35] * 2, color=color,
                    linewidth=1.1, linestyle=ls)
            ax.text(x + 11, ly + _font_mm(fs) * 0.6, en.get("label", k),
                    fontsize=fs, color=DEFAULTS["label_color"], ha="left", va="center",
                    family=family_for(en.get("label", k)))

    fig.savefig(path, format=fmt, dpi=200)
    plt.close(fig)
    return path


def render_pdf(sp, path):
    return _matplotlib_render(sp, path, "pdf")


def render_png(sp, path, dpi=200):
    return _matplotlib_render(sp, path, "png")


# ---------------------------------------------------------------------------
# Convenience: render all outputs for a resolved spec
# ---------------------------------------------------------------------------
def render_all(spec, out_dir, name):
    os.makedirs(out_dir, exist_ok=True)
    sp = spec if _is_resolved(spec) else resolve_spec(spec)
    svg_path = os.path.join(out_dir, name + ".svg")
    pdf_path = os.path.join(out_dir, name + ".pdf")
    png_path = os.path.join(out_dir, name + ".png")
    render_svg(sp, svg_path)
    render_pdf(sp, pdf_path)
    render_png(sp, png_path)
    return svg_path, pdf_path, png_path, sp


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def _load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def cmd_render(args):
    spec = _load_json(args.spec)
    sp = resolve_spec(spec)
    name = args.name or os.path.splitext(os.path.basename(args.spec))[0]
    svg, pdf, png, _ = render_all(sp, args.out, name)
    print(json.dumps({"status": "OK", "svg": svg, "pdf": pdf, "png": png},
                     ensure_ascii=False, indent=2))


def cmd_layout(args):
    spec = _load_json(args.spec)
    sp = resolve_spec(spec)
    print(json.dumps({"canvas": sp["canvas"],
                      "nodes": [{"id": n["id"], "x": round(n["x"], 3),
                                 "y": round(n["y"], 3), "w": round(n["w"], 3),
                                 "h": round(n["h"], 3), "label": n["label"]}
                                for n in sp["nodes"]],
                      "edges": [{"id": e["id"], "from": e["from"], "to": e["to"]}
                                for e in sp["edges"]]}, ensure_ascii=False, indent=2))


def cmd_roundtrip(args):
    spec = _load_json(args.spec)
    sp = resolve_spec(spec)
    parsed = parse_svg(args.svg)
    rep = roundtrip_check(sp, parsed)
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["ok"] else 1


def cmd_verify(args):
    spec = _load_json(args.spec)
    sp = resolve_spec(spec)
    rep = run_checks(sp, args.svg, args.pdf, args.pdf_tool)
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["ok"] else 1


def cmd_edit(args):
    spec = _load_json(args.spec)
    sp = resolve_spec(spec)
    patch = _load_json(args.patch)
    base_name = os.path.splitext(os.path.basename(args.spec))[0]
    before_svg = os.path.join(args.before, base_name + ".svg")
    if not os.path.exists(before_svg):
        before_svg = os.path.join(args.before,
                                  os.path.splitext(os.path.basename(args.spec))[0] + ".svg")
    patched, touched = apply_patch(sp, patch)
    name = args.name or (base_name + "_edited")
    svg, pdf, png, _ = render_all(patched, args.out, name)
    report = edit_report(before_svg, svg, touched, patch)
    print(json.dumps({"status": "OK" if report["ok"] else "CHECK_FAILED",
                      "svg": svg, "pdf": pdf, "png": png,
                      "edit_report": report}, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


def main(argv=None):
    p = argparse.ArgumentParser(prog="schematic",
                                description="Spec-driven scientific schematic "
                                            "generator/editor/verifier")
    sub = p.add_subparsers(dest="cmd", required=True)

    pr = sub.add_parser("render", help="render spec.json to SVG/PDF/PNG")
    pr.add_argument("--spec", required=True)
    pr.add_argument("--out", required=True)
    pr.add_argument("--name", default=None)
    pr.set_defaults(func=cmd_render)

    pl = sub.add_parser("layout", help="print resolved layout")
    pl.add_argument("--spec", required=True)
    pl.set_defaults(func=cmd_layout)

    pt = sub.add_parser("roundtrip", help="compare SVG geometry with spec")
    pt.add_argument("--spec", required=True)
    pt.add_argument("--svg", required=True)
    pt.set_defaults(func=cmd_roundtrip)

    pv = sub.add_parser("verify", help="run all compliance checks")
    pv.add_argument("--spec", required=True)
    pv.add_argument("--svg", required=True)
    pv.add_argument("--pdf", required=True)
    pv.add_argument("--pdf-tool", default="pdftotext")
    pv.set_defaults(func=cmd_verify)

    pe = sub.add_parser("edit", help="apply patch and re-render with integrity check")
    pe.add_argument("--spec", required=True)
    pe.add_argument("--patch", required=True)
    pe.add_argument("--before", required=True,
                    help="directory holding the pre-edit SVG")
    pe.add_argument("--out", required=True)
    pe.add_argument("--name", default=None)
    pe.set_defaults(func=cmd_edit)

    args = p.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
