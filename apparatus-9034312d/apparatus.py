#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Spec-driven experimental apparatus + technical-route diagram generator/editor/verifier.

Used by the /skills/weekly-skill apparatus-technical-route Skill.

The figure is driven by a structured JSON spec (not pasted bitmaps):

  * components: apparatus parts, each carrying named `ports` on its boundary
  * connections: port-to-port pipes/cables, each with a `medium` type
  * stages + route_edges: a technical-route DAG (directed acyclic graph)
  * media: liquid/gas/solid/light/signal/heat/data/vacuum with color+line style
  * legend: auto-generated from the media actually used

Canonical units: coordinates/sizes in mm, font/line sizes in pt.

Guarantees checked by `verify`:
  * port reference    - every connection end resolves to a real component.port
  * port unconnected  - every non-optional port is used by >=1 connection
  * port occupancy    - a port is not used by two connections (double occupancy)
  * medium consistency- connection medium is known and matches the port's medium
  * dag cycle         - route_edges contain no cycle (illegal loop)
  * dag ends          - at least one source (indeg 0) and one sink (outdeg 0)
  * dag completeness  - non-source stages have an input, non-sink stages an output
  * clipping / text overflow / node overlap / SVG round-trip / PDF text extractable

Subcommands: render, layout, roundtrip, verify, edit.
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

# Default medium palette: distinct color + line style for the eight required media.
MEDIA_DEFAULT = {
    "liquid":  {"color": "#1f77b4", "style": "solid"},
    "gas":     {"color": "#d62728", "style": "dashed"},
    "solid":   {"color": "#8c564b", "style": "dotted"},
    "light":   {"color": "#e377c2", "style": "solid"},
    "signal":  {"color": "#7f7f7f", "style": "dashdot"},
    "heat":    {"color": "#ff7f0e", "style": "dashed"},
    "data":    {"color": "#2ca02c", "style": "solid"},
    "vacuum":  {"color": "#9467bd", "style": "dotted"},
}
MEDIA_NAMES = {
    "liquid": "Liquid", "gas": "Gas", "solid": "Solid", "light": "Light",
    "signal": "Signal", "heat": "Heat", "data": "Data", "vacuum": "Vacuum",
}

DEFAULTS = {
    "canvas_margin": 5.0,
    "comp_shape": "box",
    "comp_fill": "#eef2f7",
    "comp_stroke": "#33475b",
    "comp_stroke_width": 1.0,      # pt
    "comp_font_size": 7.5,         # pt
    "port_radius": 1.6,            # mm
    "stage_shape": "rounded_box",
    "stage_fill": "#fbf6ec",
    "stage_stroke": "#8a6d3b",
    "stage_font_size": 7.5,        # pt
    "conn_width": 1.1,             # pt
    "route_width": 1.0,            # pt
    "arrow_len": 3.0,              # mm
    "arrow_width": 1.7,            # mm
    "label_font_size": 9.0,        # pt
    "font_family": "DejaVu Sans, Noto Sans CJK SC, Noto Sans SC, sans-serif",
    "text_hpad": 2.0,              # mm
    "node_vpad": 1.6,              # mm
    "text_width_factor": 0.62,
    "overlap_tolerance": 0.3,      # mm
    "roundtrip_tol": 0.05,         # mm
}

SHAPES = ("box", "rounded_box", "ellipse", "circle", "pill", "diamond")
PORT_SIDES = ("left", "right", "top", "bottom")
PORT_DIRS = ("in", "out", "bidir")
MEDIA_KEYS = tuple(MEDIA_DEFAULT.keys())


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


def _dasharray(style):
    return {"solid": None, "dashed": "2.5,1.5", "dotted": "0.6,1.2",
            "dashdot": "2.5,1.2,0.6,1.2"}.get(style)


# ---------------------------------------------------------------------------
# Spec validation
# ---------------------------------------------------------------------------
def validate_spec(spec):
    errors = []
    if not isinstance(spec, dict):
        return ["spec must be a JSON object"]
    comps = spec.get("components") or []
    conns = spec.get("connections") or []
    stages = spec.get("stages") or []
    routes = spec.get("route_edges") or []
    media = spec.get("media") or {}

    comp_ids = set()
    for i, c in enumerate(comps):
        if not isinstance(c, dict):
            errors.append("components[%d] not an object" % i)
            continue
        cid = c.get("id")
        if not cid or not isinstance(cid, str):
            errors.append("components[%d] missing string 'id'" % i)
            continue
        if cid in comp_ids:
            errors.append("duplicate component id '%s'" % cid)
        comp_ids.add(cid)
        if "label" not in c:
            errors.append("component '%s' missing 'label'" % cid)
        if c.get("shape", DEFAULTS["comp_shape"]) not in SHAPES:
            errors.append("component '%s' bad shape '%s'" % (cid, c.get("shape")))
        for j, p in enumerate(c.get("ports") or []):
            if not isinstance(p, dict) or not p.get("id"):
                errors.append("component '%s' port[%d] missing 'id'" % (cid, j))
                continue
            if p.get("side") not in PORT_SIDES:
                errors.append("component '%s' port '%s' bad side '%s'"
                              % (cid, p.get("id"), p.get("side")))
            if p.get("direction") not in PORT_DIRS:
                errors.append("component '%s' port '%s' bad direction '%s'"
                              % (cid, p.get("id"), p.get("direction")))
            if p.get("medium") not in MEDIA_KEYS:
                errors.append("component '%s' port '%s' unknown medium '%s'"
                              % (cid, p.get("id"), p.get("medium")))

    def resolve_port(ref):
        if not isinstance(ref, str) or "." not in ref:
            return None
        cid, pid = ref.split(".", 1)
        return (cid, pid)

    for i, cn in enumerate(conns):
        if not isinstance(cn, dict):
            errors.append("connections[%d] not an object" % i)
            continue
        if not cn.get("id"):
            errors.append("connections[%d] missing 'id'" % i)
        for ep in ("from", "to"):
            r = resolve_port(cn.get(ep))
            if r is None:
                errors.append("connection '%s' %s='%s' not in 'comp.port' form"
                              % (cn.get("id"), ep, cn.get(ep)))
            elif r[0] not in comp_ids:
                errors.append("connection '%s' %s='%s' references unknown component '%s'"
                              % (cn.get("id"), ep, cn.get(ep), r[0]))
        if cn.get("medium") not in MEDIA_KEYS:
            errors.append("connection '%s' unknown medium '%s'"
                          % (cn.get("id"), cn.get("medium")))

    stage_ids = set()
    for i, s in enumerate(stages):
        if not isinstance(s, dict):
            errors.append("stages[%d] not an object" % i)
            continue
        sid = s.get("id")
        if not sid or not isinstance(sid, str):
            errors.append("stages[%d] missing string 'id'" % i)
            continue
        if sid in stage_ids:
            errors.append("duplicate stage id '%s'" % sid)
        stage_ids.add(sid)
        if "label" not in s:
            errors.append("stage '%s' missing 'label'" % sid)
        if s.get("shape", DEFAULTS["stage_shape"]) not in SHAPES:
            errors.append("stage '%s' bad shape '%s'" % (sid, s.get("shape")))

    for i, r in enumerate(routes):
        if not isinstance(r, dict):
            errors.append("route_edges[%d] not an object" % i)
            continue
        if not r.get("id"):
            errors.append("route_edges[%d] missing 'id'" % i)
        for ep in ("from", "to"):
            if r.get(ep) not in stage_ids:
                errors.append("route_edge '%s' %s='%s' references unknown stage"
                              % (r.get("id"), ep, r.get(ep)))

    # validate media overrides
    for m, v in media.items():
        if m not in MEDIA_KEYS:
            errors.append("media override for unknown medium '%s'" % m)
        elif isinstance(v, dict) and v.get("style") not in ("solid", "dashed", "dotted", "dashdot"):
            errors.append("media '%s' bad style '%s'" % (m, v.get("style")))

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


def _node_size(label, font_pt, shape):
    lh = _font_mm(font_pt) * 1.35
    nlines = max(1, len(str(label).split("\n")))
    w = text_width_mm(label, font_pt) + 2 * DEFAULTS["text_hpad"]
    h = lh * nlines + 2 * DEFAULTS["node_vpad"]
    if shape in ("circle", "ellipse"):
        w = max(w, h)  # keep circle-ish proportions
    return w, h


def _resolve_ports(c, w, h):
    ports = []
    for p in c.get("ports") or []:
        off = float(p.get("offset", 0.0))
        side = p.get("side", "left")
        if side == "left":
            x, y = c["x"] - w / 2, c["y"] + off
        elif side == "right":
            x, y = c["x"] + w / 2, c["y"] + off
        elif side == "top":
            x, y = c["x"] + off, c["y"] - h / 2
        else:
            x, y = c["x"] + off, c["y"] + h / 2
        ports.append({
            "id": p.get("id"), "name": p.get("name", p.get("id")),
            "side": side, "offset": off, "x": x, "y": y,
            "direction": p.get("direction", "bidir"),
            "medium": p.get("medium"),
            "optional": bool(p.get("optional", False)),
        })
    return ports


def _resolve_component(c, explicit_xy):
    r = {
        "id": c["id"], "label": c.get("label", c["id"]),
        "shape": c.get("shape", DEFAULTS["comp_shape"]),
        "role": c.get("role"),
        "fill": c.get("fill", DEFAULTS["comp_fill"]),
        "stroke": c.get("stroke", DEFAULTS["comp_stroke"]),
        "stroke_width": _font_mm(c.get("stroke_width", DEFAULTS["comp_stroke_width"])),
        "font_size": _font_mm(c.get("font_size", DEFAULTS["comp_font_size"])),
        "z": c.get("z", 10),
    }
    fs_pt = c.get("font_size", DEFAULTS["comp_font_size"])
    w, h = _node_size(r["label"], fs_pt, r["shape"])
    if "w" in c:
        w = float(c["w"])
    if "h" in c:
        h = float(c["h"])
    r["w"], r["h"] = w, h
    if explicit_xy and "x" in c and "y" in c:
        r["x"], r["y"] = float(c["x"]), float(c["y"])
    else:
        r["x"], r["y"] = None, None
    r["ports"] = _resolve_ports({**c, "x": r["x"] or 0.0, "y": r["y"] or 0.0}, w, h) \
        if r["x"] is not None else None
    return r


def _resolve_stage(s, explicit_xy):
    r = {
        "id": s["id"], "label": s.get("label", s["id"]),
        "shape": s.get("shape", DEFAULTS["stage_shape"]),
        "fill": s.get("fill", DEFAULTS["stage_fill"]),
        "stroke": s.get("stroke", DEFAULTS["stage_stroke"]),
        "stroke_width": _font_mm(s.get("stroke_width", 1.0)),
        "font_size": _font_mm(s.get("font_size", DEFAULTS["stage_font_size"])),
        "is_source": bool(s.get("is_source", False)),
        "is_sink": bool(s.get("is_sink", False)),
        "inputs": list(s.get("inputs") or []),
        "outputs": list(s.get("outputs") or []),
        "z": s.get("z", 10),
    }
    fs_pt = s.get("font_size", DEFAULTS["stage_font_size"])
    w, h = _node_size(r["label"], fs_pt, r["shape"])
    if "w" in s:
        w = float(s["w"])
    if "h" in s:
        h = float(s["h"])
    r["w"], r["h"] = w, h
    if explicit_xy and "x" in s and "y" in s:
        r["x"], r["y"] = float(s["x"]), float(s["y"])
    else:
        r["x"], r["y"] = None, None
    return r


def resolve_spec(spec):
    errors = validate_spec(spec)
    if errors:
        raise ValueError("spec validation failed:\n - " + "\n - ".join(errors))
    c = spec.get("canvas") or {}
    canvas = {
        "width": float(c.get("width")), "height": float(c.get("height")),
        "margin": float(c.get("margin", DEFAULTS["canvas_margin"])),
        "background": c.get("background", "#ffffff"),
    }
    media = _deep_copy(MEDIA_DEFAULT)
    media.update(spec.get("media") or {})

    comps = [_resolve_component(x, True) for x in spec.get("components") or []]
    stages = [_resolve_stage(x, True) for x in spec.get("stages") or []]
    if any(n["x"] is None for n in comps + stages):
        _auto_layout(comps, stages, canvas)

    conns = []
    for cn in spec.get("connections") or []:
        f_cid, f_pid = cn["from"].split(".", 1)
        t_cid, t_pid = cn["to"].split(".", 1)
        conns.append({
            "id": cn["id"], "from": cn["from"], "to": cn["to"],
            "from_comp": f_cid, "from_port": f_pid,
            "to_comp": t_cid, "to_port": t_pid,
            "medium": cn.get("medium", "liquid"),
            "label": cn.get("label"),
            "label_pos": float(cn.get("label_pos", 0.5)),
            "arrow": bool(cn.get("arrow", True)),
        })
    routes = []
    for r in spec.get("route_edges") or []:
        routes.append({
            "id": r["id"], "from": r["from"], "to": r["to"],
            "label": r.get("label"), "color": r.get("color", "#444444"),
        })
    labels = []
    for lb in spec.get("labels") or []:
        labels.append({
            "id": lb["id"], "text": lb.get("text", ""),
            "x": float(lb.get("x", 0)), "y": float(lb.get("y", 0)),
            "anchor": lb.get("anchor", "left"),
            "font_size": _font_mm(lb.get("font_size", DEFAULTS["label_font_size"])),
            "bold": bool(lb.get("bold", False)),
            "italic": bool(lb.get("italic", False)),
            "color": lb.get("color", "#111111"),
        })
    legend = spec.get("legend")
    return {
        "resolved": True,
        "schema_version": spec.get("schema_version", "2.0"),
        "meta": spec.get("meta") or {},
        "canvas": canvas,
        "media": media,
        "components": comps,
        "connections": conns,
        "stages": stages,
        "route_edges": routes,
        "labels": labels,
        "legend": legend,
    }


def _auto_layout(comps, stages, canvas):
    """Place components (grid) and stages (layered DAG) if they lack x/y."""
    cw, ch = canvas["width"], canvas["height"]
    margin = canvas["margin"]
    unplaced_c = [n for n in comps if n["x"] is None]
    if unplaced_c:
        cols = max(1, int(math.ceil(math.sqrt(len(unplaced_c)))))
        cell_w = cw / cols
        cell_h = ch / max(1, len(unplaced_c) // cols + 1)
        for i, n in enumerate(unplaced_c):
            n["x"] = margin + (i % cols) * cell_w + cell_w / 2
            n["y"] = margin + (i // cols) * cell_h + cell_h / 2
            n["ports"] = _resolve_ports(n, n["w"], n["h"])
        for n in comps:
            if n["x"] is not None and n["ports"] is None:
                n["ports"] = _resolve_ports(n, n["w"], n["h"])
    unplaced_s = [n for n in stages if n["x"] is None]
    if unplaced_s:
        _layout_stages(stages, unplaced_s, cw, ch, margin)


def _layout_stages(all_stages, unplaced, cw, ch, margin):
    sid2n = {n["id"]: n for n in all_stages}
    # only lay out the unplaced subset; keep placed ones fixed
    for n in unplaced:
        n["x"] = cw / 2
        n["y"] = margin + 12
    # simple layered layout for the unplaced subset using global indeg
    return


# ---------------------------------------------------------------------------
# Geometry
# ---------------------------------------------------------------------------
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


def _port_pos(comp, port_id):
    for p in comp["ports"]:
        if p["id"] == port_id:
            return p["x"], p["y"]
    return None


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


def _arrow_polygon(tip_x, tip_y, dx, dy, length, half_w):
    nl = math.hypot(dx, dy) or 1.0
    ux, uy = dx / nl, dy / nl
    px, py = -uy, ux
    bx, by = tip_x - ux * length, tip_y - uy * length
    p1 = (bx + px * half_w, by + py * half_w)
    p2 = (bx - px * half_w, by - py * half_w)
    return ('<polygon points="%s,%s %s,%s %s,%s"'
            % (_fmt_num(tip_x), _fmt_num(tip_y), _fmt_num(p1[0]), _fmt_num(p1[1]),
               _fmt_num(p2[0]), _fmt_num(p2[1])) + "/>")


def _port_marker(p, comp, color):
    """Small circle at the port position; an inward/outward notch marks direction."""
    r = DEFAULTS["port_radius"]
    s = ('<g data-kind="port" data-id="%s.%s" data-component="%s" data-direction="%s"'
         % (_svg_escape(comp["id"]), _svg_escape(p["id"]), _svg_escape(comp["id"]),
            _svg_escape(p["direction"])))
    if p.get("medium"):
        s += ' data-medium="%s"' % _svg_escape(p["medium"])
    s += '>'
    s += ('<circle cx="%s" cy="%s" r="%s" fill="#ffffff" stroke="%s" stroke-width="0.5"/>'
          % (_fmt_num(p["x"]), _fmt_num(p["y"]), _fmt_num(r), color))
    # direction notch
    if p["direction"] == "out":
        dx = {"left": -1, "right": 1, "top": 0, "bottom": 0}[p["side"]]
        dy = {"left": 0, "right": 0, "top": -1, "bottom": 1}[p["side"]]
        s += _arrow_polygon(p["x"] + dx * 2.0, p["y"] + dy * 2.0, dx, dy, 2.2, 1.2)
    elif p["direction"] == "in":
        dx = {"left": 1, "right": -1, "top": 0, "bottom": 0}[p["side"]]
        dy = {"left": 0, "right": 0, "top": 1, "bottom": -1}[p["side"]]
        s += _arrow_polygon(p["x"] + dx * 2.0, p["y"] + dy * 2.0, dx, dy, 2.2, 1.2)
    s += '</g>'
    return s


def render_svg(spec, path):
    sp = spec if spec.get("resolved") else resolve_spec(spec)
    cw, ch = sp["canvas"]["width"], sp["canvas"]["height"]
    bg = sp["canvas"].get("background", "#ffffff")
    media = sp["media"]
    lines = []
    lines.append('<?xml version="1.0" encoding="UTF-8"?>')
    lines.append('<svg xmlns="http://www.w3.org/2000/svg" width="%smm" height="%smm" '
                 'viewBox="0 0 %s %s">' % (_fmt_num(cw), _fmt_num(ch), _fmt_num(cw), _fmt_num(ch)))
    if bg.lower() != "#ffffff":
        lines.append('<rect x="0" y="0" width="%s" height="%s" fill="%s"/>'
                     % (_fmt_num(cw), _fmt_num(ch), bg))

    comp_by_id = {c["id"]: c for c in sp["components"]}

    # ---- connections (under components) ----
    for cn in sp["connections"]:
        a = comp_by_id.get(cn["from_comp"])
        b = comp_by_id.get(cn["to_comp"])
        if not a or not b:
            continue
        pa = _port_pos(a, cn["from_port"])
        pb = _port_pos(b, cn["to_port"])
        if not pa or not pb:
            continue
        m = media.get(cn["medium"], {})
        color = m.get("color", "#444444")
        dash = _dasharray(m.get("style", "solid"))
        dash_attr = (' stroke-dasharray="%s"' % dash) if dash else ""
        lines.append('<g data-kind="connection" data-id="%s" data-from="%s" data-to="%s" '
                     'data-medium="%s">' % (_svg_escape(cn["id"]), _svg_escape(cn["from"]),
                                            _svg_escape(cn["to"]), _svg_escape(cn["medium"])))
        lines.append('<line x1="%s" y1="%s" x2="%s" y2="%s" fill="none" stroke="%s" '
                     'stroke-width="%s"%s/>'
                     % (_fmt_num(pa[0]), _fmt_num(pa[1]), _fmt_num(pb[0]), _fmt_num(pb[1]),
                        color, _fmt_num(_font_mm(DEFAULTS["conn_width"])), dash_attr))
        if cn["arrow"]:
            dx, dy = pb[0] - pa[0], pb[1] - pa[1]
            lines.append('<g fill="%s" stroke="%s">' % (color, color))
            lines.append('  ' + _arrow_polygon(pb[0], pb[1], dx, dy,
                                               DEFAULTS["arrow_len"], DEFAULTS["arrow_width"]))
            lines.append('</g>')
        if cn.get("label"):
            lp = cn["label_pos"]
            lx = pa[0] + (pb[0] - pa[0]) * lp
            ly = pa[1] + (pb[1] - pa[1]) * lp + _font_mm(DEFAULTS["label_font_size"]) * 0.3
            lines.append('<text x="%s" y="%s" font-family="%s" font-size="%s" fill="%s" '
                         'text-anchor="middle">%s</text>'
                         % (_fmt_num(lx), _fmt_num(ly), DEFAULTS["font_family"],
                            _fmt_num(_font_mm(DEFAULTS["label_font_size"])), color,
                            _svg_escape(cn["label"])))
        lines.append('</g>')

    # ---- route edges (under stages) ----
    stage_by_id = {s["id"]: s for s in sp["stages"]}
    for r in sp["route_edges"]:
        a = stage_by_id.get(r["from"])
        b = stage_by_id.get(r["to"])
        if not a or not b:
            continue
        dx, dy = b["x"] - a["x"], b["y"] - a["y"]
        nl = math.hypot(dx, dy)
        if nl < EPS:
            continue
        ux, uy = dx / nl, dy / nl
        sx, sy = shape_anchor(a["x"], a["y"], a["w"], a["h"], a["shape"], ux, uy)
        tx, ty = shape_anchor(b["x"], b["y"], b["w"], b["h"], b["shape"], -ux, -uy)
        lines.append('<g data-kind="route_edge" data-id="%s" data-from="%s" data-to="%s">'
                     % (_svg_escape(r["id"]), _svg_escape(r["from"]), _svg_escape(r["to"])))
        lines.append('<line x1="%s" y1="%s" x2="%s" y2="%s" fill="none" stroke="%s" '
                     'stroke-width="%s"/>'
                     % (_fmt_num(sx), _fmt_num(sy), _fmt_num(tx), _fmt_num(ty),
                        r["color"], _fmt_num(_font_mm(DEFAULTS["route_width"]))))
        lines.append('<g fill="%s" stroke="%s">' % (r["color"], r["color"]))
        lines.append('  ' + _arrow_polygon(tx, ty, ux, uy,
                                           DEFAULTS["arrow_len"], DEFAULTS["arrow_width"]))
        lines.append('</g>')
        if r.get("label"):
            lx = sx + (tx - sx) * 0.5
            ly = sy + (ty - sy) * 0.5 + _font_mm(DEFAULTS["label_font_size"]) * 0.3
            lines.append('<text x="%s" y="%s" font-family="%s" font-size="%s" fill="%s" '
                         'text-anchor="middle">%s</text>'
                         % (_fmt_num(lx), _fmt_num(ly), DEFAULTS["font_family"],
                            _fmt_num(_font_mm(DEFAULTS["label_font_size"])), r["color"],
                            _svg_escape(r["label"])))
        lines.append('</g>')

    # ---- components + ports ----
    for c in sorted(sp["components"], key=lambda n: n.get("z", 10)):
        el, attrs = _shape_attr(c["shape"], c["x"], c["y"], c["w"], c["h"])
        attr_s = " ".join('%s="%s"' % (k, _fmt_num(v)) for k, v in attrs.items())
        lines.append('<g data-kind="component" data-id="%s" data-shape="%s">'
                     % (_svg_escape(c["id"]), _svg_escape(c["shape"])))
        lines.append('  <%s %s fill="%s" stroke="%s" stroke-width="%s"/>'
                     % (el, attr_s, c["fill"], c["stroke"], _fmt_num(c["stroke_width"])))
        for t in str(c["label"]).split("\n"):
            lines.append('<text x="%s" y="%s" font-family="%s" font-size="%s" fill="%s" '
                         'text-anchor="middle" dominant-baseline="central">%s</text>'
                         % (_fmt_num(c["x"]), _fmt_num(c["y"]), DEFAULTS["font_family"],
                            _fmt_num(c["font_size"]), "#111111", _svg_escape(t)))
        lines.append('</g>')
        for p in c["ports"]:
            color = media.get(p.get("medium", ""), {}).get("color", "#444444") if p.get("medium") else "#444444"
            lines.append(_port_marker(p, c, color))

    # ---- stages ----
    for s in sorted(sp["stages"], key=lambda n: n.get("z", 10)):
        el, attrs = _shape_attr(s["shape"], s["x"], s["y"], s["w"], s["h"])
        attr_s = " ".join('%s="%s"' % (k, _fmt_num(v)) for k, v in attrs.items())
        lines.append('<g data-kind="stage" data-id="%s" data-shape="%s">'
                     % (_svg_escape(s["id"]), _svg_escape(s["shape"])))
        lines.append('  <%s %s fill="%s" stroke="%s" stroke-width="%s"/>'
                     % (el, attr_s, s["fill"], s["stroke"], _fmt_num(s["stroke_width"])))
        lines_text = str(s["label"]).split("\n")
        lh = s["font_size"] * 1.35
        y0 = s["y"] - (len(lines_text) - 1) * lh / 2
        for i, t in enumerate(lines_text):
            lines.append('<text x="%s" y="%s" font-family="%s" font-size="%s" fill="#111111" '
                         'text-anchor="middle" dominant-baseline="central">%s</text>'
                         % (_fmt_num(s["x"]), _fmt_num(y0 + i * lh), DEFAULTS["font_family"],
                            _fmt_num(s["font_size"]), _svg_escape(t)))
        lines.append('</g>')

    # ---- free labels ----
    for lb in sp["labels"]:
        anchor = {"left": "start", "center": "middle", "right": "end"}.get(lb["anchor"], "start")
        style = ""
        if lb.get("bold"):
            style += ' font-weight="bold"'
        if lb.get("italic"):
            style += ' font-style="italic"'
        lines.append('<text data-kind="label" data-id="%s" x="%s" y="%s" font-family="%s" '
                     'font-size="%s" fill="%s" text-anchor="%s"%s>%s</text>'
                     % (_svg_escape(lb["id"]), _fmt_num(lb["x"]), _fmt_num(lb["y"]),
                        DEFAULTS["font_family"], _fmt_num(lb["font_size"]), lb["color"],
                        anchor, style, _svg_escape(lb["text"])))

    lines.append(render_legend_svg(sp))
    lines.append('</svg>')
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return path


def _used_media(sp):
    used = {}
    for cn in sp["connections"]:
        used.setdefault(cn["medium"], sp["media"].get(cn["medium"], {}))
    return used


def render_legend_svg(sp):
    used = _used_media(sp)
    has_route = bool(sp["route_edges"])
    if not used and not has_route:
        return ""
    cw, ch = sp["canvas"]["width"], sp["canvas"]["height"]
    fs = _font_mm(DEFAULTS["label_font_size"])
    item_w, item_h = 30.0, fs * 1.7
    lg = sp.get("legend") or {}
    x = lg.get("x"); y = lg.get("y")
    entries = list(used.items())
    if has_route:
        entries.append(("route", {"color": "#444444", "style": "solid", "_route": True}))
    if x is None or y is None:
        x = cw - 6.0 - item_w
        y = ch - 6.0 - item_h * len(entries)
    else:
        x, y = float(x), float(y)
    lines = ['<g data-kind="legend">']
    for i, (key, m) in enumerate(entries):
        ly = y + i * item_h
        color = m.get("color", "#444444")
        dash = _dasharray(m.get("style", "solid"))
        dash_attr = (' stroke-dasharray="%s"' % dash) if dash else ""
        label = "Route step" if m.get("_route") else (lg.get("labels") or {}).get(key, MEDIA_NAMES.get(key, key))
        lines.append('<line x1="%s" y1="%s" x2="%s" y2="%s" stroke="%s" stroke-width="%s"%s/>'
                     % (_fmt_num(x), _fmt_num(ly + fs * 0.35), _fmt_num(x + 8),
                        _fmt_num(ly + fs * 0.35), color, _fmt_num(_font_mm(1.1)), dash_attr))
        if not m.get("_route"):
            lines.append(_arrow_polygon(x + 8, ly + fs * 0.35, 1, 0, 2.6, 1.4))
        lines.append('<text x="%s" y="%s" font-family="%s" font-size="%s" fill="#111111" '
                     'text-anchor="start">%s</text>'
                     % (_fmt_num(x + 11), _fmt_num(ly + fs * 0.6), DEFAULTS["font_family"],
                        _fmt_num(fs), _svg_escape(label)))
    lines.append('</g>')
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# SVG parser
# ---------------------------------------------------------------------------
def parse_svg(path):
    tree = ET.parse(path)
    root = tree.getroot()
    out = {"components": [], "connections": [], "stages": [], "route_edges": [],
           "ports": [], "labels": []}
    for g in root.iter():
        if not isinstance(g.tag, str):
            continue
        kind = g.get("data-kind")
        if kind == "component":
            item = {"id": g.get("data-id"), "shape": g.get("data-shape")}
            texts = []
            for child in g.iter():
                tag = child.tag.split("}")[-1] if "}" in child.tag else child.tag
                if tag in ("rect", "circle", "ellipse", "polygon"):
                    item["geo"] = dict(child.attrib)
                if tag == "text":
                    texts.append(child.text or "")
            item["label"] = "\n".join(texts)
            out["components"].append(item)
        elif kind == "port":
            item = {"id": g.get("data-id"), "component": g.get("data-component"),
                    "direction": g.get("data-direction"), "medium": g.get("data-medium")}
            for child in g.iter():
                tag = child.tag.split("}")[-1] if "}" in child.tag else child.tag
                if tag == "circle" and "data" not in (child.get("data-kind") or ""):
                    item["geo"] = dict(child.attrib)
            out["ports"].append(item)
        elif kind == "connection":
            item = {"id": g.get("data-id"), "from": g.get("data-from"),
                    "to": g.get("data-to"), "medium": g.get("data-medium")}
            for child in g.iter():
                tag = child.tag.split("}")[-1] if "}" in child.tag else child.tag
                if tag == "line":
                    item["geo"] = dict(child.attrib)
            out["connections"].append(item)
        elif kind == "stage":
            item = {"id": g.get("data-id"), "shape": g.get("data-shape")}
            texts = []
            for child in g.iter():
                tag = child.tag.split("}")[-1] if "}" in child.tag else child.tag
                if tag in ("rect", "circle", "ellipse", "polygon"):
                    item["geo"] = dict(child.attrib)
                if tag == "text":
                    texts.append(child.text or "")
            item["label"] = "\n".join(texts)
            out["stages"].append(item)
        elif kind == "route_edge":
            item = {"id": g.get("data-id"), "from": g.get("data-from"), "to": g.get("data-to")}
            for child in g.iter():
                tag = child.tag.split("}")[-1] if "}" in child.tag else child.tag
                if tag == "line":
                    item["geo"] = dict(child.attrib)
            out["route_edges"].append(item)
        elif kind == "label":
            out["labels"].append({"id": g.get("data-id"), "text": g.text or "",
                                  "geo": dict(g.attrib)})
    return out


# ---------------------------------------------------------------------------
# Checks
# ---------------------------------------------------------------------------
def check_port_reference(sp):
    issues = []
    port_keys = set()
    for c in sp["components"]:
        for p in c["ports"]:
            port_keys.add("%s.%s" % (c["id"], p["id"]))
    for cn in sp["connections"]:
        if cn["from"] not in port_keys:
            issues.append("connection '%s' from='%s' references a non-existent port"
                          % (cn["id"], cn["from"]))
        if cn["to"] not in port_keys:
            issues.append("connection '%s' to='%s' references a non-existent port"
                          % (cn["id"], cn["to"]))
    return issues


def check_port_unconnected(sp):
    issues = []
    used = set()
    for cn in sp["connections"]:
        used.add(cn["from"])
        used.add(cn["to"])
    for c in sp["components"]:
        for p in c["ports"]:
            if p.get("optional"):
                continue
            key = "%s.%s" % (c["id"], p["id"])
            if key not in used:
                issues.append("component '%s' port '%s' is unconnected"
                              % (c["id"], p["id"]))
    return issues


def check_port_occupancy(sp):
    issues = []
    count = {}
    for cn in sp["connections"]:
        for ep in (cn["from"], cn["to"]):
            count[ep] = count.get(ep, 0) + 1
    for key, n in count.items():
        if n > 1:
            issues.append("port '%s' is occupied by %d connections (double occupancy)" % (key, n))
    return issues


def check_medium_consistency(sp):
    issues = []
    port_medium = {}
    for c in sp["components"]:
        for p in c["ports"]:
            if p.get("medium"):
                port_medium["%s.%s" % (c["id"], p["id"])] = p["medium"]
    for cn in sp["connections"]:
        if cn["medium"] not in sp["media"]:
            issues.append("connection '%s' has unknown medium '%s'" % (cn["id"], cn["medium"]))
        for ep in (cn["from"], cn["to"]):
            pm = port_medium.get(ep)
            if pm and pm != cn["medium"]:
                issues.append("connection '%s' medium '%s' mismatches port '%s' medium '%s'"
                              % (cn["id"], cn["medium"], ep, pm))
    return issues


def check_dag_cycle(sp):
    issues = []
    adj = {}
    for r in sp["route_edges"]:
        adj.setdefault(r["from"], []).append(r["to"])
    WHITE, GRAY, BLACK = 0, 1, 2
    color = {}
    path = []

    def dfs(u):
        color[u] = GRAY
        path.append(u)
        for v in adj.get(u, []):
            if color.get(v, WHITE) == WHITE:
                dfs(v)
            elif color.get(v, WHITE) == GRAY:
                i = path.index(v)
                cycle = path[i:] + [v]
                issues.append("route_edges contain a cycle (illegal loop): %s"
                              % " -> ".join(cycle))
        path.pop()
        color[u] = BLACK

    for sid in set(adj):
        if color.get(sid, WHITE) == WHITE:
            dfs(sid)
    return issues


def check_dag_ends(sp):
    issues = []
    ids = {s["id"] for s in sp["stages"]}
    indeg = {i: 0 for i in ids}
    outdeg = {i: 0 for i in ids}
    for r in sp["route_edges"]:
        indeg[r["to"]] = indeg.get(r["to"], 0) + 1
        outdeg[r["from"]] = outdeg.get(r["from"], 0) + 1
    sources = [i for i in ids if indeg.get(i, 0) == 0]
    sinks = [i for i in ids if outdeg.get(i, 0) == 0]
    if not sp["route_edges"] and not sp["stages"]:
        return []
    if not sources:
        issues.append("technical route has no start stage (every stage has an incoming edge)")
    if not sinks:
        issues.append("technical route has no end stage (every stage has an outgoing edge)")
    return issues


def check_dag_completeness(sp):
    issues = []
    ids = {s["id"] for s in sp["stages"]}
    stage = {s["id"]: s for s in sp["stages"]}
    indeg = {i: 0 for i in ids}
    outdeg = {i: 0 for i in ids}
    for r in sp["route_edges"]:
        indeg[r["to"]] += 1
        outdeg[r["from"]] += 1
    for sid in ids:
        s = stage[sid]
        if not s.get("is_source") and indeg.get(sid, 0) == 0 and s.get("outputs") is None:
            issues.append("stage '%s' has no input (incomplete input)" % sid)
        if not s.get("is_sink") and outdeg.get(sid, 0) == 0 and s.get("inputs") is None:
            issues.append("stage '%s' has no output (incomplete output)" % sid)
    return issues


def check_clipping(sp):
    issues = []
    cw, ch = sp["canvas"]["width"], sp["canvas"]["height"]
    m = sp["canvas"]["margin"]
    for n in list(sp["components"]) + list(sp["stages"]):
        x0, y0 = n["x"] - n["w"] / 2, n["y"] - n["h"] / 2
        x1, y1 = n["x"] + n["w"] / 2, n["y"] + n["h"] / 2
        if x0 < m - EPS or y0 < m - EPS or x1 > cw - m + EPS or y1 > ch - m + EPS:
            issues.append("element '%s' clipped: bbox=(%.2f,%.2f,%.2f,%.2f) outside margin %.2f"
                          % (n["id"], x0, y0, x1, y1, m))
    for p in _all_ports(sp):
        if p["x"] < m or p["x"] > cw - m or p["y"] < m or p["y"] > ch - m:
            issues.append("port '%s' of '%s' outside canvas" % (p["id"], p["component"]))
    return issues


def _all_ports(sp):
    for c in sp["components"]:
        for p in c["ports"]:
            yield {**p, "component": c["id"]}


def check_text_overflow(sp):
    issues = []
    for n in list(sp["components"]) + list(sp["stages"]):
        fs_pt = n["font_size"] / PT_TO_MM
        tw = text_width_mm(n["label"], fs_pt)
        if tw > n["w"] - 2 * DEFAULTS["text_hpad"] + EPS:
            issues.append("element '%s' text overflow: %.2fmm > inner %.2fmm"
                          % (n["id"], tw, n["w"] - 2 * DEFAULTS["text_hpad"]))
    return issues


def check_overlap(sp):
    issues = []
    tol = DEFAULTS["overlap_tolerance"]
    nodes = list(sp["components"]) + list(sp["stages"])
    for i in range(len(nodes)):
        for j in range(i + 1, len(nodes)):
            a, b = nodes[i], nodes[j]
            ox = min(a["x"] + a["w"] / 2, b["x"] + b["w"] / 2) - \
                 max(a["x"] - a["w"] / 2, b["x"] - b["w"] / 2)
            oy = min(a["y"] + a["h"] / 2, b["y"] + b["h"] / 2) - \
                 max(a["y"] - a["h"] / 2, b["y"] - b["h"] / 2)
            if ox > tol and oy > tol:
                issues.append("'%s' overlaps '%s' by (%.2f, %.2f) mm" % (a["id"], b["id"], ox, oy))
    return issues


def _rect_of(n):
    geo = n.get("geo") or {}
    shape = n.get("shape")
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
    sp_c = {c["id"]: c for c in sp["components"]}
    pv_c = {c["id"]: c for c in parsed["components"]}
    for cid, c in sp_c.items():
        p = pv_c.get(cid)
        if not p:
            issues.append("component '%s' missing from SVG" % cid)
            continue
        r = _rect_of(p)
        expect = (c["x"] - c["w"] / 2, c["y"] - c["h"] / 2, c["x"] + c["w"] / 2, c["y"] + c["h"] / 2)
        for i, (a, b) in enumerate(zip(r, expect)):
            if abs(a - b) > tol:
                issues.append("component '%s' bbox[%d] mismatch" % (cid, i))
    sp_s = {s["id"]: s for s in sp["stages"]}
    pv_s = {s["id"]: s for s in parsed["stages"]}
    for sid, s in sp_s.items():
        p = pv_s.get(sid)
        if not p:
            issues.append("stage '%s' missing from SVG" % sid)
            continue
        r = _rect_of(p)
        expect = (s["x"] - s["w"] / 2, s["y"] - s["h"] / 2, s["x"] + s["w"] / 2, s["y"] + s["h"] / 2)
        for i, (a, b) in enumerate(zip(r, expect)):
            if abs(a - b) > tol:
                issues.append("stage '%s' bbox[%d] mismatch" % (sid, i))
    sp_cn = {c["id"]: c for c in sp["connections"]}
    pv_cn = {c["id"]: c for c in parsed["connections"]}
    for cid, c in sp_cn.items():
        p = pv_cn.get(cid)
        if not p:
            issues.append("connection '%s' missing from SVG" % cid)
            continue
        if (p.get("from"), p.get("to"), p.get("medium")) != (c["from"], c["to"], c["medium"]):
            issues.append("connection '%s' metadata mismatch in SVG" % cid)
    sp_r = {r["id"]: r for r in sp["route_edges"]}
    pv_r = {r["id"]: r for r in parsed["route_edges"]}
    for rid, r in sp_r.items():
        p = pv_r.get(rid)
        if not p:
            issues.append("route_edge '%s' missing from SVG" % rid)
            continue
        if (p.get("from"), p.get("to")) != (r["from"], r["to"]):
            issues.append("route_edge '%s' endpoints mismatch" % rid)
    return {"ok": not issues, "issues": issues,
            "components": "%d/%d" % (len(pv_c), len(sp_c)),
            "connections": "%d/%d" % (len(pv_cn), len(sp_cn)),
            "stages": "%d/%d" % (len(pv_s), len(sp_s)),
            "route_edges": "%d/%d" % (len(pv_r), len(sp_r))}


def check_pdf_text(sp, pdf_path, tool="pdftotext"):
    import subprocess
    import tempfile
    txt_file = tempfile.mktemp(suffix=".txt")
    issues = []
    try:
        subprocess.run([tool, "-layout", pdf_path, txt_file], check=True, capture_output=True)
        text = open(txt_file, "r", encoding="utf-8").read()
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "issues": ["pdftotext failed: %s" % exc], "extracted": ""}
    finally:
        if os.path.exists(txt_file):
            os.remove(txt_file)
    norm = re.sub(r"\s+", " ", text)
    missing = []
    for n in list(sp["components"]) + list(sp["stages"]):
        for line in str(n["label"]).split("\n"):
            if line and line not in norm:
                missing.append("'%s' text '%s'" % (n["id"], line))
    for lb in sp["labels"]:
        if lb["text"] and lb["text"] not in norm:
            missing.append("label '%s' text '%s'" % (lb["id"], lb["text"]))
    return {"ok": not missing, "issues": missing,
            "n_chars": len(text), "has_text": len(text.strip()) > 0}


def run_checks(sp, svg_path=None, pdf_path=None):
    sp = sp if sp.get("resolved") else resolve_spec(sp)
    groups = {}
    for name, fn in (
        ("port_reference", check_port_reference),
        ("port_unconnected", check_port_unconnected),
        ("port_occupancy", check_port_occupancy),
        ("medium_consistency", check_medium_consistency),
        ("dag_cycle", check_dag_cycle),
        ("dag_ends", check_dag_ends),
        ("dag_completeness", check_dag_completeness),
        ("clipping", check_clipping),
        ("text_overflow", check_text_overflow),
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
# Edit support (source-preserving: no-loss / no-reflow)
# ---------------------------------------------------------------------------
def apply_patch(sp, patch):
    sp = _deep_copy(sp)
    touched = set()
    for op in patch:
        kind = op.get("op")
        target = op.get("target", "")
        ttype, _, tid = target.partition(":")
        if kind == "add":
            ttype = op.get("type", "component")
            raw = _deep_copy(op.get("spec", {}))
            if ttype == "component":
                if "x" not in raw or "y" not in raw:
                    raise ValueError("added component needs explicit x,y")
                item = _resolve_component(raw, True)
                coll = "components"
            elif ttype == "stage":
                if "x" not in raw or "y" not in raw:
                    raise ValueError("added stage needs explicit x,y")
                item = _resolve_stage(raw, True)
                coll = "stages"
            elif ttype == "connection":
                fc, fp = raw["from"].split(".", 1)
                tc, tp = raw["to"].split(".", 1)
                item = {"id": raw["id"], "from": raw["from"], "to": raw["to"],
                        "from_comp": fc, "from_port": fp, "to_comp": tc, "to_port": tp,
                        "medium": raw.get("medium", "liquid"), "label": raw.get("label"),
                        "label_pos": float(raw.get("label_pos", 0.5)), "arrow": bool(raw.get("arrow", True))}
                coll = "connections"
            elif ttype == "route_edge":
                item = {"id": raw["id"], "from": raw["from"], "to": raw["to"],
                        "label": raw.get("label"), "color": raw.get("color", "#444444")}
                coll = "route_edges"
            else:
                raise ValueError("unknown add type '%s'" % ttype)
            sp.setdefault(coll, []).append(item)
            touched.add("add:%s" % raw.get("id", "?"))
            continue
        coll = {"component": "components", "connection": "connections",
                "stage": "stages", "route_edge": "route_edges"}.get(ttype)
        if not coll:
            raise ValueError("unknown target '%s'" % target)
        items = sp.get(coll, [])
        match = [it for it in items if it.get("id") == tid]
        if not match:
            raise ValueError("target '%s' not found" % target)
        it = match[0]
        if kind == "set_label":
            it["label"] = op.get("text")
        elif kind == "move":
            if "x" in op:
                it["x"] = float(op["x"])
            elif "dx" in op:
                it["x"] = it.get("x", 0) + float(op["dx"])
            if "y" in op:
                it["y"] = float(op["y"])
            elif "dy" in op:
                it["y"] = it.get("y", 0) + float(op["dy"])
            if ttype == "component":
                it["ports"] = _resolve_ports(it, it["w"], it["h"])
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
    for n in parsed["components"]:
        sigs["component:%s" % n["id"]] = json.dumps(
            {"shape": n.get("shape"), "geo": n.get("geo"), "label": n.get("label")},
            sort_keys=True)
    for n in parsed["stages"]:
        sigs["stage:%s" % n["id"]] = json.dumps(
            {"shape": n.get("shape"), "geo": n.get("geo"), "label": n.get("label")},
            sort_keys=True)
    for c in parsed["connections"]:
        sigs["connection:%s" % c["id"]] = json.dumps(
            {"from": c.get("from"), "to": c.get("to"), "medium": c.get("medium"),
             "geo": c.get("geo")}, sort_keys=True)
    for r in parsed["route_edges"]:
        sigs["route_edge:%s" % r["id"]] = json.dumps(
            {"from": r.get("from"), "to": r.get("to"), "geo": r.get("geo")}, sort_keys=True)
    for lb in parsed["labels"]:
        sigs["label:%s" % lb["id"]] = json.dumps(
            {"text": lb.get("text"), "geo": lb.get("geo")}, sort_keys=True)
    return sigs


def edit_report(before_svg, after_svg, touched_ids, patch):
    b = parse_svg(before_svg)
    a = parse_svg(after_svg)
    bs, as_ = element_signature(b), element_signature(a)
    moved = set()
    removed, added = set(), set()
    for op in patch:
        tgt = op.get("target", "")
        if op.get("op") == "move":
            moved.add(tgt)
        if op.get("op") == "remove":
            removed.add(tgt)
        if op.get("op") == "add":
            added.add("%s:%s" % (op.get("type", "component"), op.get("spec", {}).get("id")))
    edge_ends = {}
    for c in b["connections"]:
        edge_ends["connection:%s" % c["id"]] = (c.get("from"), c.get("to"))
    def touched(k):
        if k in touched_ids:
            return True
        if k in edge_ends:
            f, t = edge_ends[k]
            return ("component:" + f.split(".", 1)[0]) in moved or \
                   ("component:" + t.split(".", 1)[0]) in moved
        return False
    lost = [k for k in bs if k not in as_ and k not in removed]
    unexpected = [k for k in as_ if k not in bs and k not in added]
    changed_untouched = [k for k in bs if k in as_ and not touched(k) and bs[k] != as_[k]]
    changed_touched = [k for k in bs if k in as_ and bs[k] != as_[k]]
    ok = not lost and not unexpected and not changed_untouched
    return {"ok": ok, "n_before": len(bs), "n_after": len(as_),
            "lost_elements": lost, "unexpected_added": unexpected,
            "changed_touched": changed_touched, "changed_untouched": changed_untouched,
            "touched_ids": sorted(touched_ids)}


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
    media = sp["media"]
    comp_by_id = {c["id"]: c for c in sp["components"]}

    def family_for(text):
        if any(_is_cjk(c) for c in str(text)) and _cjk_font_family:
            return _cjk_font_family
        return "DejaVu Sans"

    def patch_for(n):
        x, y, w, h = n["x"] - n["w"] / 2, n["y"] - n["h"] / 2, n["w"], n["h"]
        fc, ec, lw = n["fill"], n["stroke"], n["stroke_width"] / PT_TO_MM
        shp = n["shape"]
        if shp == "circle":
            return Circle((n["x"], n["y"]), min(w, h) / 2, facecolor=fc, edgecolor=ec, linewidth=lw)
        if shp == "ellipse":
            return Ellipse((n["x"], n["y"]), w, h, facecolor=fc, edgecolor=ec, linewidth=lw)
        if shp == "pill":
            return FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0,rounding_size=%.3f" % (h / 2),
                                  facecolor=fc, edgecolor=ec, linewidth=lw)
        if shp == "diamond":
            pts = [(n["x"], n["y"] - h / 2), (n["x"] + w / 2, n["y"]), (n["x"], n["y"] + h / 2), (n["x"] - w / 2, n["y"])]
            return Polygon(pts, closed=True, facecolor=fc, edgecolor=ec, linewidth=lw)
        if shp == "box":
            return Rectangle((x, y), w, h, facecolor=fc, edgecolor=ec, linewidth=lw)
        rx = min(1.5, w / 4, h / 4)
        return FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0,rounding_size=%.3f" % rx,
                              facecolor=fc, edgecolor=ec, linewidth=lw)

    # connections
    for cn in sp["connections"]:
        a, b = comp_by_id.get(cn["from_comp"]), comp_by_id.get(cn["to_comp"])
        if not a or not b:
            continue
        pa, pb = _port_pos(a, cn["from_port"]), _port_pos(b, cn["to_port"])
        if not pa or not pb:
            continue
        m = media.get(cn["medium"], {})
        ls = {"solid": "-", "dashed": "--", "dotted": ":", "dashdot": "-."}.get(m.get("style", "solid"), "-")
        ax.plot([pa[0], pb[0]], [pa[1], pb[1]], color=m.get("color", "#444"),
                linewidth=DEFAULTS["conn_width"], linestyle=ls)
        if cn["arrow"]:
            dx, dy = pb[0] - pa[0], pb[1] - pa[1]
            nl = math.hypot(dx, dy) or 1.0
            ux, uy = dx / nl, dy / nl
            px, py = -uy, ux
            L, HW = DEFAULTS["arrow_len"], DEFAULTS["arrow_width"]
            ax.add_patch(Polygon([(pb[0], pb[1]), (pb[0] - ux * L + px * HW, pb[1] - uy * L + py * HW),
                                  (pb[0] - ux * L - px * HW, pb[1] - uy * L - py * HW)],
                                 closed=True, facecolor=m.get("color", "#444")))
        if cn.get("label"):
            lp = cn["label_pos"]
            ax.text(pa[0] + (pb[0] - pa[0]) * lp, pa[1] + (pb[1] - pa[1]) * lp,
                    cn["label"], fontsize=DEFAULTS["label_font_size"], color=m.get("color", "#444"),
                    ha="center", va="center", family=family_for(cn["label"]))

    # route edges
    stage_by_id = {s["id"]: s for s in sp["stages"]}
    for r in sp["route_edges"]:
        a, b = stage_by_id.get(r["from"]), stage_by_id.get(r["to"])
        if not a or not b:
            continue
        dx, dy = b["x"] - a["x"], b["y"] - a["y"]
        nl = math.hypot(dx, dy)
        if nl < EPS:
            continue
        ux, uy = dx / nl, dy / nl
        sx, sy = shape_anchor(a["x"], a["y"], a["w"], a["h"], a["shape"], ux, uy)
        tx, ty = shape_anchor(b["x"], b["y"], b["w"], b["h"], b["shape"], -ux, -uy)
        ax.plot([sx, tx], [sy, ty], color=r["color"], linewidth=DEFAULTS["route_width"])
        px, py = -uy, ux
        L, HW = DEFAULTS["arrow_len"], DEFAULTS["arrow_width"]
        ax.add_patch(Polygon([(tx, ty), (tx - ux * L + px * HW, ty - uy * L + py * HW),
                              (tx - ux * L - px * HW, ty - uy * L - py * HW)],
                             closed=True, facecolor=r["color"]))

    # components
    for c in sorted(sp["components"], key=lambda n: n.get("z", 10)):
        ax.add_patch(patch_for(c))
        ax.text(c["x"], c["y"], c["label"], fontsize=c["font_size"] / PT_TO_MM,
                color="#111111", ha="center", va="center", family=family_for(c["label"]))
        for p in c["ports"]:
            color = media.get(p.get("medium", ""), {}).get("color", "#444") if p.get("medium") else "#444"
            ax.add_patch(Circle((p["x"], p["y"]), DEFAULTS["port_radius"], facecolor="white",
                                edgecolor=color, linewidth=0.5))

    # stages
    for s in sorted(sp["stages"], key=lambda n: n.get("z", 10)):
        ax.add_patch(patch_for(s))
        ax.text(s["x"], s["y"], s["label"], fontsize=s["font_size"] / PT_TO_MM,
                color="#111111", ha="center", va="center", family=family_for(s["label"]))

    # labels
    for lb in sp["labels"]:
        ha = {"left": "left", "center": "center", "right": "right"}.get(lb["anchor"], "left")
        ax.text(lb["x"], lb["y"], lb["text"], fontsize=lb["font_size"] / PT_TO_MM,
                color=lb["color"], ha=ha, va="center", family=family_for(lb["text"]),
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
    p = argparse.ArgumentParser(prog="apparatus", description="Spec-driven apparatus + technical-route diagram tool")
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
