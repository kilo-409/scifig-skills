"""Deterministic layout: spec (entities/relations/groups) -> Scene items.

The layout is intentionally rule-based rather than free-form, because the scored
property is scientific correctness of structure (direction, hierarchy, grouping),
not decoration.  Every rule here is reversible: given the spec and this file, the
same geometry is produced on every run, which is what makes an edit reproducible.
"""
from __future__ import annotations

import math
import sys

import scifig_bio

from scifig_core import (Canvas, FontBook, INK, MUTED, HAIR, PALETTE, TINTS,
                         MM_PER_PT, PT_PER_MM, polyline_d)

# relation grammar ------------------------------------------------------------
REL = {
    "activate":   {"head": "arrow", "color": INK,    "dash": None, "label": "促进", "glyph": "→"},
    "inhibit":    {"head": "bar",   "color": "#B2182B", "dash": None, "label": "抑制", "glyph": "⊣"},
    "sequence":   {"head": "arrow", "color": MUTED,  "dash": None, "label": "时序", "glyph": "→"},
    "transport":  {"head": "arrow", "color": "#0072B2", "dash": "1.6,1.2", "label": "转运", "glyph": "⇢"},
    "catalyze":   {"head": "arrow", "color": "#009E73", "dash": None, "label": "催化", "glyph": "⇢"},
    "bind":       {"head": "none",  "color": MUTED,  "dash": None, "label": "结合", "glyph": "—"},
    "contains":   {"head": "none",  "color": HAIR,   "dash": None, "label": "包含", "glyph": "⊃"},
    "promote":    {"head": "arrow", "color": INK,    "dash": None, "label": "促进", "glyph": "→"},
    "suppress":   {"head": "bar",   "color": "#B2182B", "dash": None, "label": "抑制", "glyph": "⊣"},
    "flow":       {"head": "arrow", "color": MUTED,  "dash": None, "label": "流程", "glyph": "→"},
}
ALIASES = {"activation": "activate", "positive": "activate", "up": "activate",
           "inhibition": "inhibit", "negative": "inhibit", "repress": "inhibit",
           "down": "inhibit", "block": "inhibit", "next": "sequence",
           "then": "sequence", "move": "transport", "secrete": "transport",
           "part_of": "contains", "include": "contains", "complex": "bind"}

EDGE_TYPES = {"activate", "inhibit", "sequence", "transport", "catalyze",
              "bind", "promote", "suppress", "flow"}
scifig_bio.install(sys.modules[__name__])


def canon_rel(t: str) -> str:
    t = (t or "").strip().lower().replace(" ", "_")
    t = ALIASES.get(t, t)
    return t if t in REL else "activate"


class Node:
    def __init__(self, spec, fonts: FontBook, style):
        self.spec = spec
        self.id = spec["id"]
        self.label = spec.get("label") or spec.get("name") or self.id
        self.type = spec.get("type", "entity")
        self.group = spec.get("group")
        self.inside = spec.get("inside")
        self.shape = spec.get("shape", "roundrect")
        self.size_pt = float(spec.get("font_pt", style["font_pt"]))
        self.bold = bool(spec.get("bold", False))
        self.color = spec.get("color") or self._type_color(style)
        self.fill = spec.get("fill") or TINTS.get(self.color, "#FFFFFF")
        pad_x, pad_y = 2.6, 1.7
        max_text = float(spec.get("max_text_mm", style.get("max_text_mm", 32)))
        self.lines = fonts.wrap(self.label, max_text, self.size_pt, self.bold)
        tw = max([fonts.text_width_mm(l, self.size_pt, self.bold) for l in self.lines] + [0])
        th = len(self.lines) * fonts.line_height_mm(self.size_pt)
        self.w = float(spec.get("width_mm") or max(tw + 2 * pad_x, style.get("min_node_w", 16)))
        self.h = float(spec.get("height_mm") or max(th + 2 * pad_y, style.get("min_node_h", 9)))
        if self.shape == "diamond":
            self.w *= 1.55
            self.h *= 1.35
        self.x = spec.get("pos", [None, None])[0]
        self.y = spec.get("pos", [None, None])[1]
        self.col = 0
        self.row = 0

    def _type_color(self, style):
        m = style.get("type_colors", {})
        if self.type in m:
            return m[self.type]
        keys = list(style.get("type_order", []))
        if self.type in keys:
            return PALETTE[keys.index(self.type) % len(PALETTE)]
        return INK

    @property
    def box(self):
        return (self.x, self.y, self.w, self.h)

    @property
    def cx(self):
        return self.x + self.w / 2

    @property
    def cy(self):
        return self.y + self.h / 2


def build(spec: dict, fonts: FontBook, style: dict | None = None):
    """Return (canvas, report).  Tries progressively tighter styles until the
    figure fits the requested width, so a dense graph does not silently become
    a 240 mm-wide figure no journal will accept."""
    base = dict(DEFAULT_STYLE, **(spec.get("style") or {}), **(style or {}))
    variants = [base]
    for k in (0.8, 0.65):
        v = dict(base)
        v["gap_x"] = base["gap_x"] * k
        v["max_text_mm"] = base["max_text_mm"] * (0.85 if k > 0.7 else 0.72)
        v["font_pt"] = base["font_pt"] * (0.95 if k > 0.7 else 0.9)
        v["min_node_w"] = base["min_node_w"] * 0.9
        variants.append(v)
    best = None
    for v in variants:
        cv, report = _build_once(spec, fonts, v)
        if best is None:
            best = (cv, report)
        if not report.get("width_expanded"):
            best = (cv, report)
            break
    return best


def _build_once(spec: dict, fonts: FontBook, style: dict | None = None):
    """Return (canvas, report).  spec is the validated figure spec."""
    style = dict(DEFAULT_STYLE, **(spec.get("style") or {}), **(style or {}))
    direction = (spec.get("direction") or style.get("direction") or "LR").upper()
    title = spec.get("title", "")
    canvas_mm = (spec.get("canvas") or {})
    W = float(canvas_mm.get("width_mm") or style["width_mm"])
    H = float(canvas_mm.get("height_mm") or style["height_mm"])
    cv = Canvas(W, H, title=title, desc=spec.get("caption", ""))
    cv.meta = {"fonts": {"cjk": fonts.cjk_family, "latin": fonts.latin_family},
               "font_cjk": fonts.cjk_family, "font_latin": fonts.latin_family,
               "style": style.get("name", "default")}
    report = {"overlaps": [], "warnings": [], "canvas_expanded": False,
              "nodes": {}, "edges": {}}

    nodes = {}
    for e in spec.get("entities", []):
        n = Node(e, fonts, style)
        nodes[n.id] = n
    rels = []
    for r in spec.get("relations", []):
        t = canon_rel(r.get("type"))
        if t == "contains":
            continue  # containment is drawn as nesting, not as an edge
        if r.get("from") not in nodes or r.get("to") not in nodes:
            report["warnings"].append(f"relation {r.get('id')} references unknown entity; dropped")
            continue
        rels.append({"id": r.get("id") or f"R{len(rels)+1}", "from": r["from"],
                     "to": r["to"], "type": t, "label": r.get("label", ""),
                     "evidence": r.get("evidence", {}), "spec": r})

    _assign_depth(nodes, rels, direction, report)
    groups = _place(nodes, rels, spec, style, fonts, direction, cv, report)
    _draw(cv, nodes, rels, spec, style, fonts, report)
    return cv, report


DEFAULT_STYLE = {
    "name": "default",
    "font_pt": 7.2,
    "title_pt": 9.5,
    "legend_pt": 6.6,
    "width_mm": 180.0,
    "height_mm": 120.0,
    "min_node_w": 16.0,
    "min_node_h": 9.0,
    "max_text_mm": 32.0,
    "gap_x": 17.0,
    "gap_y": 6.5,
    "margin": 7.0,
    "title_h": 12.0,
    "direction": "LR",
    "type_order": ["protein", "gene", "metabolite", "cell", "process", "compartment", "stimulus"],
    "type_colors": {},
}


# --------------------------------------------------------------------- depth
def _assign_depth(nodes, rels, direction, report):
    import collections
    out = collections.defaultdict(list)
    indeg = {k: 0 for k in nodes}
    for r in rels:
        out[r["from"]].append(r["to"])
        indeg[r["to"]] = indeg.get(r["to"], 0) + 1
    depth = {k: 0 for k in nodes}
    # Kahn-style longest path; cycles are broken by ignoring the edge that closes
    order, indeg2 = [], dict(indeg)
    q = [k for k, v in indeg2.items() if v == 0] or list(nodes)[:1]
    seen = set()
    while len(order) < len(nodes):
        if not q:
            rest = [k for k in nodes if k not in seen]
            if not rest:
                break
            report["warnings"].append(f"cycle detected near {rest[0]}; back edges routed as feedback")
            q = [rest[0]]
        cur = q.pop(0)
        if cur in seen:
            continue
        seen.add(cur)
        order.append(cur)
        for nxt in out.get(cur, []):
            depth[nxt] = max(depth[nxt], depth[cur] + 1)
            indeg2[nxt] -= 1
            if indeg2[nxt] <= 0 and nxt not in seen:
                q.append(nxt)
    for k in nodes:
        nodes[k].col = depth.get(k, 0)
    _ = direction


# --------------------------------------------------------------- row layout
def _has_membrane(spec):
    return any((g.get("kind") or "box") == "membrane" for g in spec.get("groups", []) or [])


def _place_rows(nodes, rels, spec, style, fonts, cv, report):
    """Compartment rows: one horizontal band per compartment, in declared order.

    Pathway figures read top-to-bottom by compartment (extracellular -> membrane ->
    cytoplasm -> nucleus); inside a row the reading direction follows graph depth.
    A membrane row is a thin band and its receptors are centred on the bilayer.
    """
    margin = style["margin"]
    title_h = style.get("title_h", 8) if spec.get("title") else 0
    y = margin + title_h + 4
    groups = {}
    gspecs = [g for g in (spec.get("groups") or [])]
    order = {g.get("id"): i for i, g in enumerate(gspecs)}
    for g in gspecs:
        members = [n for n in nodes.values() if n.group == g.get("id")]
        kind = (g.get("kind") or "box")
        if not members and kind != "membrane":
            continue
        if kind == "membrane":
            h = float(g.get("height_mm", 5.4))
            cy = y + h / 2
            members.sort(key=lambda n: (n.col, spec_order(spec, n.id)))
            total = sum(n.w for n in members) + style["gap_x"] * max(len(members) - 1, 0)
            x = margin + max(0.0, (cv.w - 2 * margin - total) / 2)
            for n in members:
                n.x, n.y = x, cy - n.h / 2
                x += n.w + style["gap_x"]
            g["_geom"] = (margin - 4.0, y, cv.w - 2 * (margin - 4.0), h)
            groups[g.get("id")] = {"spec": g, "members": members, "x": margin - 4.0,
                                   "y": y, "w": cv.w - 2 * (margin - 4.0), "h": h,
                                   "band": True}
            y += h + 12
            continue
        row_h = max([n.h for n in members] + [11])
        members.sort(key=lambda n: (n.col, spec_order(spec, n.id)))
        total = sum(n.w for n in members) + style["gap_x"] * max(len(members) - 1, 0)
        avail = cv.w - 2 * margin
        if total > avail and len(members) > 1:  # wrap long rows into two lines
            half = len(members) // 2 + len(members) % 2
            chunks = [members[:half], members[half:]]
        else:
            chunks = [members]
        gy = y - 5.0
        for chunk in chunks:
            tw = sum(n.w for n in chunk) + style["gap_x"] * max(len(chunk) - 1, 0)
            x = margin + max(0.0, (avail - tw) / 2)
            for n in chunk:
                n.x, n.y = x, y + (row_h - n.h) / 2
                x += n.w + style["gap_x"]
            y += row_h + style["gap_y"]
        gh = (y - style["gap_y"] - gy) + 4.0
        g["_geom"] = (margin - 4.0, gy, cv.w - 2 * (margin - 4.0), gh)
        groups[g.get("id")] = {"spec": g, "members": members, "x": margin - 4.0,
                               "y": gy,
                               "w": cv.w - 2 * (margin - 4.0),
                               "h": gh}
        y += 6
    loose = [n for n in nodes.values() if not n.group]
    if loose:
        total = sum(n.w for n in loose) + style["gap_x"] * max(len(loose) - 1, 0)
        x = margin + max(0.0, (cv.w - 2 * margin - total) / 2)
        for n in loose:
            n.x, n.y = x, y
            x += n.w + style["gap_x"]
        y += max(n.h for n in loose)
    _ = order
    return groups, y


# --------------------------------------------------------------------- place
def _place(nodes, rels, spec, style, fonts, direction, cv, report):
    mode = (spec.get("layout") or "").lower()
    if mode == "rows" or (not mode and _has_membrane(spec)):
        groups, bottom = _place_rows(nodes, rels, spec, style, fonts, cv, report)
        if (spec.get("canvas") or {}).get("auto_height", True):
            cv.h = max(cv.h, round(bottom + 26, 1))
        for n in nodes.values():
            report["nodes"][n.id] = [round(n.x, 2), round(n.y, 2), round(n.w, 2), round(n.h, 2)]
        report["node_meta"] = {n.id: {"x": round(n.x, 2), "y": round(n.y, 2),
                                      "w": round(n.w, 2), "h": round(n.h, 2),
                                      "group": n.group, "color": n.color, "type": n.type}
                               for n in nodes.values()}
        report["groups"] = {gid: {"x": round(g["x"], 2), "y": round(g["y"], 2),
                                  "w": round(g["w"], 2), "h": round(g["h"], 2),
                                  "kind": (g["spec"].get("kind") or "box"),
                                  "members": [n.id for n in g["members"]]}
                            for gid, g in groups.items()}
        report["rels"] = [{"id": r["id"], "from": r["from"], "to": r["to"],
                           "type": r["type"],
                           "feedback": bool((r.get("spec") or {}).get("feedback")),
                           "dash": bool(REL.get(r["type"], {}).get("dash"))}
                          for r in rels]
        return groups
    margin = style["margin"]
    # nested entities sit inside their host: host grows to contain them
    for n in nodes.values():
        if n.inside and n.inside in nodes:
            host = nodes[n.inside]
            n._nested = True
            host.w = max(host.w, n.w + 8)
            host.h = max(host.h, n.h + 12)
    free = [n for n in nodes.values() if not getattr(n, "_nested", False)]

    cols = {}
    for n in free:
        cols.setdefault(n.col, []).append(n)
    col_keys = sorted(cols)
    for c in col_keys:
        cols[c].sort(key=lambda n: spec_order(spec, n.id))
    _barycenter(cols, col_keys, rels)
    col_w = {c: max(n.w for n in cols[c]) for c in col_keys}
    col_h = {c: sum(n.h for n in cols[c]) + style["gap_y"] * (len(cols[c]) - 1) for c in col_keys}

    if direction == "LR":
        top = margin + style.get("title_h", 8) + 2
        legend_h = _legend_plan(spec, style, fonts)[2] + 6 if \
            (spec.get("legend") or {}).get("show") is not False else 4
        avail_w = cv.w - 2 * margin
        total_w = sum(col_w[c] for c in col_keys) + style["gap_x"] * (len(col_keys) - 1)
        if total_w <= avail_w:
            bands = [list(col_keys)]
        else:  # balanced folding: 4+3 reads better than 5+2
            n_bands = int(math.ceil(total_w / avail_w))
            per = int(math.ceil(len(col_keys) / n_bands))
            bands = [list(col_keys[i:i + per]) for i in range(0, len(col_keys), per)]
        y_cursor = top
        for bi, band in enumerate(bands):
            band_h = max(col_h[c] for c in band)
            x = margin
            for c in band:
                order = cols[c]
                y = y_cursor + max(0, (band_h - col_h[c]) / 2)
                for n in order:
                    if n.x is None:
                        n.x = x + (col_w[c] - n.w) / 2
                    if n.y is None:
                        n.y = y
                    y += n.h + style["gap_y"]
                x += col_w[c] + style["gap_x"]
            y_cursor += band_h + style.get("band_gap", 16.0)
        fit = y_cursor + legend_h
        if (spec.get("canvas") or {}).get("auto_height", True) and fit < cv.h:
            cv.h = round(fit, 1)
        avail_h = max(cv.h - top - margin - legend_h, 30)
    else:
        y = margin + style.get("title_h", 8)
        for c in col_keys:
            order = cols[c]
            total_w = sum(n.w for n in order) + style["gap_x"] * (len(order) - 1)
            x = margin + max(0, (cv.w - 2 * margin - total_w) / 2)
            for n in order:
                if n.x is None:
                    n.x = x
                if n.y is None:
                    n.y = y
                x += n.w + style["gap_x"]
            y += max(n.h for n in order) + style["gap_y"] * 1.8

    for n in nodes.values():
        pos = n.spec.get("pos")
        if pos and len(pos) == 2 and pos[0] is not None:
            n.x, n.y = float(pos[0]), float(pos[1])

    for n in nodes.values():
        if getattr(n, "_nested", False) and n.inside in nodes:
            host = nodes[n.inside]
            n.x = host.cx - n.w / 2
            n.y = host.y + host.h - n.h - 3.2

    _relax_overlaps(free, style["gap_y"] * 0.6, report)

    groups = {}
    for g in spec.get("groups", []):
        members = [n for n in nodes.values() if n.group == g["id"]]
        if members:
            groups[g["id"]] = {"spec": g, "members": members}
    _box_groups(groups, style, fonts)
    _resolve_group_overlaps(groups, nodes, style, report)
    scifig_bio.band_geometry(groups, cv, style, spec)

    maxx = max([n.x + n.w for n in nodes.values()] + [margin])
    maxy = max([n.y + n.h for n in nodes.values()] + [margin])
    for g in groups.values():
        maxx = max(maxx, g["x"] + g["w"]); maxy = max(maxy, g["y"] + g["h"])
    need_w, need_h = maxx + margin, maxy + margin + 6
    if need_w > cv.w + 0.5:
        report["width_expanded"] = True
    if need_w > cv.w or need_h > cv.h:
        if (spec.get("canvas") or {}).get("auto_expand", True):
            cv.w = max(cv.w, need_w + 2)
            cv.h = max(cv.h, need_h + 2)
            report["canvas_expanded"] = True
        else:
            report["warnings"].append(f"content {need_w:.0f}x{need_h:.0f}mm exceeds canvas")
    for n in nodes.values():
        report["nodes"][n.id] = [round(n.x, 2), round(n.y, 2), round(n.w, 2), round(n.h, 2)]
    report["node_meta"] = {n.id: {"x": round(n.x, 2), "y": round(n.y, 2),
                                  "w": round(n.w, 2), "h": round(n.h, 2),
                                  "group": n.group, "color": n.color, "type": n.type}
                           for n in nodes.values()}
    report["groups"] = {gid: {"x": round(g["x"], 2), "y": round(g["y"], 2),
                              "w": round(g["w"], 2), "h": round(g["h"], 2),
                              "kind": (g["spec"].get("kind") or "box"),
                              "members": [n.id for n in g["members"]]}
                        for gid, g in (groups or {}).items()}
    report["rels"] = [{"id": r["id"], "from": r["from"], "to": r["to"],
                       "type": r["type"], "feedback": bool((r.get("spec") or {}).get("feedback")),
                       "dash": bool(REL.get(r["type"], {}).get("dash"))}
                      for r in rels]
    return groups


def _barycenter(cols, col_keys, rels, iters=3):
    """Order each column by the mean position of its neighbours (reduces crossings)."""
    preds, succs = {}, {}
    for r in rels:
        preds.setdefault(r["to"], []).append(r["from"])
        succs.setdefault(r["from"], []).append(r["to"])
    pos = {}
    for c in col_keys:
        for i, n in enumerate(cols[c]):
            pos[n.id] = i
    for _ in range(iters):
        changed = False
        for c in col_keys[1:]:
            def score(n):
                ys = [pos[p] for p in preds.get(n.id, []) if p in pos]
                return sum(ys) / len(ys) if ys else pos.get(n.id, 0)
            new = sorted(cols[c], key=score)
            if [n.id for n in new] != [n.id for n in cols[c]]:
                changed = True
            cols[c] = new
            for i, n in enumerate(new):
                pos[n.id] = i
        for c in reversed(col_keys[:-1]):
            def score2(n):
                ys = [pos[q] for q in succs.get(n.id, []) if q in pos]
                return sum(ys) / len(ys) if ys else pos.get(n.id, 0)
            new = sorted(cols[c], key=score2)
            cols[c] = new
            for i, n in enumerate(new):
                pos[n.id] = i
        if not changed:
            break


def H0(spec, style):
    return float((spec.get("canvas") or {}).get("height_mm") or style["height_mm"])


def spec_order(spec, nid):
    for i, e in enumerate(spec.get("entities", [])):
        if e.get("id") == nid:
            return e.get("order", i)
    return 0


def _relax_overlaps(nodes, gap, report, iters=60):
    for _ in range(iters):
        moved = False
        for i in range(len(nodes)):
            for j in range(i + 1, len(nodes)):
                a, b = nodes[i], nodes[j]
                ax, ay, aw, ah = a.x, a.y, a.w, a.h
                bx, by, bw, bh = b.x, b.y, b.w, b.h
                ox = min(ax + aw, bx + bw) - max(ax, bx)
                oy = min(ay + ah, by + bh) - max(ay, by)
                if ox > 0.5 and oy > 0:
                    if oy < (ah + bh) / 2:
                        shift = (oy + gap) / 2
                        if ay + ah / 2 <= by + bh / 2:
                            a.y -= shift; b.y += shift
                        else:
                            a.y += shift; b.y -= shift
                        moved = True
        if not moved:
            break
    for i in range(len(nodes)):
        for j in range(i + 1, len(nodes)):
            a, b = nodes[i], nodes[j]
            if (min(a.x + a.w, b.x + b.w) - max(a.x, b.x) > 0.5 and
                    min(a.y + a.h, b.y + b.h) - max(a.y, b.y) > 0.5):
                report["overlaps"].append([a.id, b.id])


def _box_groups(groups, style, fonts):
    for gid, g in groups.items():
        m = g["members"]
        pad_l, pad_r, pad_t, pad_b = 4.0, 4.0, 6.6, 3.4
        g["x"] = min(n.x for n in m) - pad_l
        g["y"] = min(n.y for n in m) - pad_t
        g["w"] = max(n.x + n.w for n in m) - g["x"] + pad_r
        g["h"] = max(n.y + n.h for n in m) - g["y"] + pad_b


def _resolve_group_overlaps(groups, nodes, style, report):
    keys = list(groups)
    for _ in range(12):
        moved = False
        for i in range(len(keys)):
            for j in range(i + 1, len(keys)):
                A, B = groups[keys[i]], groups[keys[j]]
                ox = min(A["x"] + A["w"], B["x"] + B["w"]) - max(A["x"], B["x"])
                oy = min(A["y"] + A["h"], B["y"] + B["h"]) - max(A["y"], B["y"])
                if ox > 0 and oy > 0:
                    shift = oy / 2 + 1.2
                    if A["y"] + A["h"] / 2 <= B["y"] + B["h"] / 2:
                        _move_group(A, -shift); _move_group(B, shift)
                    else:
                        _move_group(A, shift); _move_group(B, -shift)
                    moved = True
        if not moved:
            break


def _move_group(g, dy):
    g["y"] += dy
    for n in g["members"]:
        n.y += dy


# --------------------------------------------------------------------- draw
def _draw(cv, nodes, rels, spec, style, fonts, report):
    margin = style["margin"]
    occupied = []
    for g in spec.get("groups", []):
        members = [n for n in nodes.values() if n.group == g["id"]]
        if not members:
            continue
        if g.get("_geom"):
            x, y, w, h = g["_geom"]
        else:
            x = min(n.x for n in members) - 4.0
            y = min(n.y for n in members) - 6.6
            w = max(n.x + n.w for n in members) - x + 4.0
            h = max(n.y + n.h for n in members) - y + 3.4
        is_band = (g.get("kind") or "box") == "membrane"
        fill = g.get("fill", "#E8EEF2" if is_band else "#F7F9FA")
        if is_band:
            # bilayer: lipid-head lines above and below a light interior
            cv.rect(x, y, w, h, fill=fill, stroke="none", sw=0.0, rx=0.0,
                    layer="containers", parent=f"grp-{g['id']}", id=f"container-{g['id']}",
                    meta={"role": "membrane", "ref": g["id"],
                          "evidence": ev_str(g.get("evidence"))})
            for yy, eid in ((y, "outer"), (y + h, "inner")):
                cv.path(f"M {x:.2f} {yy:.2f} L {x + w:.2f} {yy:.2f}",
                        points=[(x, yy), (x + w, yy)], stroke=HAIR, sw=1.1,
                        layer="containers", parent=f"grp-{g['id']}",
                        id=f"membrane-{eid}-{g['id']}",
                        meta={"role": "membrane-leaflet", "ref": g["id"], "side": eid})
        else:
            cv.rect(x, y, w, h, fill=fill, stroke=HAIR, sw=0.6, rx=2.0,
                    layer="containers", parent=f"grp-{g['id']}", id=f"container-{g['id']}",
                    meta={"role": "compartment", "ref": g["id"],
                          "evidence": ev_str(g.get("evidence"))})
        lab = g.get("label", "")
        if lab:
            cv.text(x + 2.4, y + 1.4, [lab], size=style["legend_pt"], color=MUTED,
                    anchor="left", layer="containers", parent=f"grp-{g['id']}",
                    id=f"label-{g['id']}", meta={"role": "compartment-label", "ref": g["id"],
                                                 "evidence": ev_str(g.get("evidence"))})
        occupied.append((x, y, w, h))

    for n in nodes.values():
        meta = {"role": "entity", "ref": n.id, "evidence": ev_str(n.spec.get("evidence"))}
        if n.shape == "ellipse":
            cv.ellipse(n.cx, n.cy, n.w / 2, n.h / 2, fill=n.fill, stroke=n.color, sw=0.7,
                       parent=f"grp-{n.group}" if n.group else None,
                       id=f"node-{n.id}", meta=meta)
        elif n.shape == "diamond":
            pts = [(n.cx, n.y), (n.x + n.w, n.cy), (n.cx, n.y + n.h), (n.x, n.cy)]
            cv.polygon(pts, fill=n.fill, stroke=n.color, sw=0.7,
                       parent=f"grp-{n.group}" if n.group else None,
                       id=f"node-{n.id}", meta=meta)
        else:
            rx = n.h / 2 if n.shape == "stadium" else 1.4
            cv.rect(n.x, n.y, n.w, n.h, fill=n.fill, stroke=n.color, sw=0.7, rx=rx,
                    parent=f"grp-{n.group}" if n.group else None,
                    id=f"node-{n.id}", meta=meta)
        th = len(n.lines) * fonts.line_height_mm(n.size_pt)
        cv.text(n.cx, n.cy - th / 2, n.lines, size=n.size_pt, bold=n.bold,
                color=n.spec.get("text_color", INK), anchor="middle",
                parent=f"grp-{n.group}" if n.group else None,
                id=f"text-{n.id}", meta=meta, width=n.w)

    occupied += [(n.x - 0.6, n.y - 0.6, n.w + 1.2, n.h + 1.2) for n in nodes.values()]
    slots = _slot_map(rels, nodes, style)
    lanes = {}
    for r in rels:
        _draw_edge(cv, nodes[r["from"]], nodes[r["to"]], r, style, fonts, lanes,
                   report, occupied, list(nodes.values()), slots)

    if spec.get("title"):
        cv.text(margin, margin, [spec["title"]], size=style["title_pt"], bold=True,
                anchor="left", layer="labels", id="figure-title", meta={"role": "title"})

    for p in spec.get("panels", []):
        box = p.get("box") or [margin, margin, cv.w - 2 * margin, cv.h - 2 * margin]
        cv.text(box[0], box[1], [p.get("label", "")], size=style["title_pt"], bold=True,
                anchor="left", layer="labels", id=f"panel-{p.get('label','')}",
                meta={"role": "panel-label"})

    _legend(cv, rels, nodes, spec, style, fonts, report, occupied)
    _notes(cv, spec, style, fonts)


def _edge_side(a, b, direction):
    if direction == "LR":
        return ("R", "L") if b.cx >= a.cx else ("L", "R")
    return ("B", "T") if b.cy >= a.cy else ("T", "B")


def _anchor(n, side, frac=0.5):
    if side == "R":
        return (n.x + n.w, n.y + n.h * frac)
    if side == "L":
        return (n.x, n.y + n.h * frac)
    if side == "T":
        return (n.x + n.w * frac, n.y)
    return (n.x + n.w * frac, n.y + n.h)


def _slot_map(rels, nodes, style):
    sides = {}
    for r in rels:
        a, b = nodes[r["from"]], nodes[r["to"]]
        s_side, t_side = _edge_side(a, b, style["direction"])
        sides.setdefault((a.id, s_side), []).append((r["id"], "s"))
        sides.setdefault((b.id, t_side), []).append((r["id"], "t"))
    slots = {}
    for key, lst in sides.items():
        for i, (rid, role) in enumerate(lst):
            slots[(key[0], key[1], rid, role)] = (i + 1) / (len(lst) + 1)
    return slots


def _draw_edge(cv, a, b, r, style, fonts, lanes, report, occupied, all_nodes=(),
               slots=None):
    g = REL[r["type"]]
    s_side, t_side = _edge_side(a, b, style["direction"])
    key = (a.id, b.id)
    lane = lanes.get(key, 0)
    lanes[key] = lane + 1
    slots = slots or {}
    p0 = _anchor(a, s_side, slots.get((a.id, s_side, r["id"], "s"), 0.5))
    p1 = _anchor(b, t_side, slots.get((b.id, t_side, r["id"], "t"), 0.5))
    jitter = (lane % 4) * 2.2 * (1 if lane % 2 else -1)

    boxes = [(n.x, n.y, n.w, n.h) for n in all_nodes if n.id not in (a.id, b.id)]
    pts = _route(p0, p1, s_side, t_side, boxes)
    report["lanes"] = len(lanes)
    pts = _simplify(pts)
    d = polyline_d(pts)
    meta = {"role": "relation", "ref": r["id"], "evidence": ev_str(r.get("evidence"))}
    cv.path(d, points=pts, fill="none", stroke=g["color"], sw=0.85, dash=g["dash"],
            id=f"edge-{r['id']}", meta=meta)
    _arrowhead(cv, pts, g["head"], g["color"], r["id"], meta)
    badge = g.get("badge")
    if badge:
        mid = _point_at(pts, 0.32 if (r.get("label") or "") else 0.5)
        rr = 1.5 if len(str(badge)) < 2 else 1.9
        cv.ellipse(mid[0], mid[1], rr, rr, fill="#FFFFFF", stroke=g["color"], sw=0.55,
                   layer="edges", id=f"badge-{r['id']}",
                   meta={"role": "relation-badge", "ref": r["id"], "text": str(badge)})
        cv.text(mid[0] - rr, mid[1] - rr + 0.45, [str(badge)],
                size=4.6, color=g["color"], anchor="left", layer="edges",
                id=f"badgetext-{r['id']}",
                meta={"role": "relation-badge-text", "ref": r["id"]}, width=2 * rr)

    lab = r.get("label") or ""
    if lab and style.get("edge_labels", True):
        txt = fonts.wrap(lab, 26, style["legend_pt"])
        w = max(fonts.text_width_mm(t, style["legend_pt"]) for t in txt) + 1.4
        h = len(txt) * fonts.line_height_mm(style["legend_pt"]) + 1.0
        pos = _place_label(pts, w, h, occupied)
        occupied.append((pos[0] - w / 2, pos[1] - h / 2, w, h))
        cv.rect(pos[0] - w / 2, pos[1] - h / 2, w, h, fill="#FFFFFF", stroke="none",
                sw=0, layer="edges", id=f"edgelabel-bg-{r['id']}",
                meta={"role": "edge-label-bg", "ref": r["id"]})
        cv.text(pos[0], pos[1] - h / 2 + 0.55, txt, size=style["legend_pt"], color=g["color"],
                anchor="middle", id=f"edgelabel-{r['id']}",
                meta={"role": "edge-label", "ref": r["id"],
                      "evidence": ev_str(r.get("evidence"))}, width=w)
    report["edges"][r["id"]] = [[round(p[0], 2), round(p[1], 2)] for p in pts]


def _point_at(pts, frac):
    segs = [(math.dist(pts[i], pts[i + 1]), i) for i in range(len(pts) - 1)]
    total = sum(s for s, _ in segs) or 1
    target = total * frac
    acc = 0
    for L, i in segs:
        if acc + L >= target:
            f = (target - acc) / (L or 1)
            return (pts[i][0] + (pts[i + 1][0] - pts[i][0]) * f,
                    pts[i][1] + (pts[i + 1][1] - pts[i][1]) * f)
        acc += L
    return pts[-1]


def _place_label(pts, w, h, occupied):
    best, best_pen = None, 1e9
    for frac in (0.5, 0.42, 0.58, 0.34, 0.66, 0.26, 0.74):
        p = _point_at(pts, frac)
        box = (p[0] - w / 2, p[1] - h / 2, w, h)
        pen = 0.0
        for o in occupied:
            ox = min(box[0] + box[2], o[0] + o[2]) - max(box[0], o[0])
            oy = min(box[1] + box[3], o[1] + o[3]) - max(box[1], o[1])
            if ox > 0 and oy > 0:
                pen += ox * oy
        if pen < best_pen:
            best, best_pen = p, pen
        if pen == 0:
            break
    return best


def _simplify(pts):
    out = [pts[0]]
    for p in pts[1:]:
        if abs(p[0] - out[-1][0]) < 0.01 and abs(p[1] - out[-1][1]) < 0.01:
            continue
        out.append(p)
    if len(out) > 2:
        res = [out[0]]
        for i in range(1, len(out) - 1):
            a, b, c = res[-1], out[i], out[i + 1]
            if (abs(a[0] - b[0]) < 0.01 and abs(b[0] - c[0]) < 0.01) or \
               (abs(a[1] - b[1]) < 0.01 and abs(b[1] - c[1]) < 0.01):
                continue
            res.append(b)
        res.append(out[-1])
        out = res
    return out


def _arrowhead(cv, pts, kind, color, rid, meta):
    if kind == "none" or len(pts) < 2:
        return
    (x0, y0), (x1, y1) = pts[-2], pts[-1]
    ang = math.atan2(y1 - y0, x1 - x0)
    L, Wd = 3.1, 1.15
    if kind == "arrow":
        bx, by = x1 - L * math.cos(ang), y1 - L * math.sin(ang)
        px, py = -math.sin(ang), math.cos(ang)
        pts_ = [(x1, y1), (bx + Wd * px, by + Wd * py), (bx - Wd * px, by - Wd * py)]
        cv.polygon(pts_, fill=color, stroke=color, sw=0.2,
                   id=f"head-{rid}", meta=dict(meta, role="arrowhead"))
    elif kind == "bar":
        px, py = -math.sin(ang), math.cos(ang)
        half = 2.0
        p1 = (x1 + half * px, y1 + half * py)
        p2 = (x1 - half * px, y1 - half * py)
        cv.path(polyline_d([p1, p2]), points=[p1, p2], stroke=color, sw=1.6,
                id=f"head-{rid}", meta=dict(meta, role="inhibition-bar"))


def _legend_plan(spec, style, fonts):
    leg = spec.get("legend") or {}
    if leg.get("show") is False:
        return [], 0.0, 0.0
    entries = leg.get("entries")
    if not entries:
        types, tcol = [], {}
        for r in spec.get("relations", []):
            t = canon_rel(r.get("type"))
            if t in REL and t not in types:
                types.append(t)
        entries = [{"glyph_key": t, "label": REL[t]["label"], "kind": "relation"}
                   for t in types]
        etypes = []
        for e in spec.get("entities", []):
            ty = e.get("type", "entity")
            if ty != "entity" and ty not in etypes:
                etypes.append(ty)
                tcol[ty] = None
        for ty in etypes:
            entries.append({"glyph_key": ty, "label": ty, "kind": "type"})
    for e in (spec.get("encoding") or []):
        lab = f"{e.get('channel', '')}: {e.get('meaning', '')}".strip(": ")
        if e.get("scale"):
            lab = f"{lab} ({e['scale']})"
        entries.append({"glyph_key": f"enc:{e.get('channel')}", "label": lab,
                        "kind": "encoding", "color": e.get("symbol"),
                        "channel": e.get("channel"), "symbol": e.get("symbol")})
    if not entries:
        return [], 0.0, 0.0
    size = style["legend_pt"]
    w = max(fonts.text_width_mm(e["label"], size) for e in entries) + 14
    h = len(entries) * 5.2 + 3.6
    return entries, w, h


def _legend(cv, rels, nodes, spec, style, fonts, report, occupied):
    leg = spec.get("legend") or {}
    entries, w, h = _legend_plan(spec, style, fonts)
    if not entries:
        return
    tcol = {n.type: n.color for n in nodes.values() if n.type != "entity"}
    for e in entries:
        if e.get("kind") == "type" and not e.get("color"):
            e = dict(e)
    entries = [dict(e, color=e.get("color") or tcol.get(e.get("glyph_key"))) for e in entries]
    size = style["legend_pt"]
    row_h = 5.2
    mx = style["margin"]
    if leg.get("box"):
        x, y = leg["box"][0], leg["box"][1]
    else:
        max_bottom = max([o[1] + o[3] for o in occupied] + [0])
        y = max(cv.h - mx - h, max_bottom + 3.0)
        if y + h + mx > cv.h:
            cv.h = round(y + h + mx, 1)
        x = cv.w - mx - w if leg.get("position", "bottom-right").endswith("right") else mx
    cv.rect(x, y, w, h, fill="#FFFFFF", stroke=HAIR, sw=0.4, rx=1.2,
            id="legend-box", meta={"role": "legend"})
    for i, e in enumerate(entries):
        cy = y + 2.4 + i * row_h + row_h / 2 - 1.2
        if e.get("kind") == "encoding":
            _encoding_glyph(cv, x + 3.4, cy, e, i)
        else:
            _legend_glyph(cv, x + 3.4, cy, e, i)
        cv.text(x + 8.6, cy - size * 0.62 * MM_PER_PT, [e["label"]], size=size,
                anchor="left", id=f"legend-text-{i+1}",
                meta={"role": "legend-entry", "ref": e.get("glyph_key", "")})


def _encoding_glyph(cv, x, cy, e, i=0):
    ch = (e.get("channel") or "color").lower()
    col = e.get("color") or INK
    if ch == "color":
        cv.rect(x - 1.6, cy - 1.6, 3.2, 3.2, fill=col, stroke=col, sw=0.3, rx=0.6,
                id=f"legend-swatch-enc-{i}", meta={"role": "legend-encoding", "channel": ch})
    elif ch == "width":
        cv.path(f"M {x - 2.6:.2f} {cy:.2f} L {x + 2.6:.2f} {cy:.2f}",
                points=[(x - 2.6, cy), (x + 2.6, cy)], stroke=col, sw=float(e.get("sw", 1.6)),
                layer="labels", id=f"legend-swatch-enc-{i}",
                meta={"role": "legend-encoding", "channel": ch})
    elif ch == "size":
        for k, r in enumerate((0.9, 1.5, 2.1)):
            cv.ellipse(x - 2.0 + k * 2.0, cy, r, r, fill=col, stroke=col, sw=0.25,
                       layer="labels", id=f"legend-swatch-enc-{i}-{k}",
                       meta={"role": "legend-encoding", "channel": ch})
    else:
        cv.rect(x - 1.6, cy - 1.6, 3.2, 3.2, fill="none", stroke=col, sw=0.5, rx=0.6,
                id=f"legend-swatch-enc-{i}", meta={"role": "legend-encoding", "channel": ch})


def _legend_glyph(cv, x, cy, e, i=0):
    kind = e.get("kind")
    if kind == "relation" or e.get("glyph_key") in REL:
        g = REL.get(canon_rel(e.get("glyph_key", "")), REL["activate"])
        cv.path(polyline_d([(x, cy), (x + 3.6, cy)]), points=[(x, cy), (x + 3.6, cy)],
                stroke=g["color"], sw=0.85, dash=g["dash"], id=f"legend-glyph-{i}")
        if g["head"] == "arrow":
            cv.polygon([(x + 3.6, cy), (x + 0.7, cy - 1.0), (x + 0.7, cy + 1.0)],
                       fill=g["color"], stroke=g["color"], sw=0.2, id=f"legend-head-{i}")
        elif g["head"] == "bar":
            cv.path(polyline_d([(x + 3.6, cy - 1.8), (x + 3.6, cy + 1.8)]),
                    points=[(x + 3.6, cy - 1.8), (x + 3.6, cy + 1.8)],
                    stroke=g["color"], sw=1.6, id=f"legend-bar-{i}")
    else:
        col = e.get("color") or PALETTE[i % len(PALETTE)]
        cv.rect(x, cy - 1.6, 3.2, 3.2, fill=TINTS.get(col, "#FFFFFF"), stroke=col,
                sw=0.7, rx=0.7, id=f"legend-swatch-{i}")


def _notes(cv, spec, style, fonts):
    notes = spec.get("notes", [])
    if not notes:
        return
    y = cv.h - style["margin"] - 3
    for i, nt in enumerate(notes):
        lines = fonts.wrap(nt["text"], cv.w - 2 * style["margin"] - 6, 6.2)
        cv.text(style["margin"], y - len(lines) * 6.2 * 1.32 * MM_PER_PT + 1.0, lines,
                size=6.2, color=MUTED, anchor="left", id=f"note-{i+1}",
                meta={"role": "note", "evidence": ev_str(nt.get("evidence"))})
        y -= len(lines) * 6.2 * 1.32 * MM_PER_PT + 2.0


# ------------------------------------------------------------------ routing
def _seg_hits(p, q, boxes, pad=1.0):
    x0, x1 = sorted((p[0], q[0]))
    y0, y1 = sorted((p[1], q[1]))
    for (bx, by, bw, bh) in boxes:
        if x1 > bx - pad and x0 < bx + bw + pad and y1 > by - pad and y0 < by + bh + pad:
            return True
    return False


def _nearest(cands, p):
    return min(cands, key=lambda c: abs(c[0] - p[0]) + abs(c[1] - p[1]))


def _route(p0, p1, side0, side1, boxes):
    """Orthogonal route that does not cross entity boxes (A* on candidate lines)."""
    import heapq

    def out_pt(p, side):
        d = {"R": (2.6, 0), "L": (-2.6, 0), "T": (0, -2.6), "B": (0, 2.6)}[side]
        return (p[0] + d[0], p[1] + d[1])

    a, b = out_pt(p0, side0), out_pt(p1, side1)
    xs, ys = {a[0], b[0]}, {a[1], b[1]}
    for (bx, by, bw, bh) in boxes:
        xs |= {bx - 3.0, bx + bw + 3.0}
        ys |= {by - 3.0, by + bh + 3.0}
    xs, ys = sorted(xs), sorted(ys)
    xi = {x: i for i, x in enumerate(xs)}
    yi = {y: i for i, y in enumerate(ys)}

    def free(x, y):
        return not any(x > bx - 0.4 and x < bx + bw + 0.4 and
                       y > by - 0.4 and y < by + bh + 0.4 for (bx, by, bw, bh) in boxes)

    pts = [(x, y) for x in xs for y in ys if free(x, y)]
    if not pts:
        return _fallback(p0, p1, side0, side1)
    start, goal = _nearest(pts, a), _nearest(pts, b)
    pt_set = set(pts)
    nb = {}
    for (x, y) in pts:
        adj = []
        for j in (xi[x] - 1, xi[x] + 1):
            if 0 <= j < len(xs):
                q = (xs[j], y)
                if q in pt_set and not _seg_hits((x, y), q, boxes, pad=0.6):
                    adj.append(q)
        for j in (yi[y] - 1, yi[y] + 1):
            if 0 <= j < len(ys):
                q = (x, ys[j])
                if q in pt_set and not _seg_hits((x, y), q, boxes, pad=0.6):
                    adj.append(q)
        nb[(x, y)] = adj

    def h(p):
        return abs(p[0] - goal[0]) + abs(p[1] - goal[1])

    best = {(start, None): 0.0}
    heap = [(h(start), 0.0, start, None)]
    prev = {}
    found = None
    while heap:
        f, g, p, d = heapq.heappop(heap)
        if p == goal:
            found = (p, d)
            break
        if g > best.get((p, d), 1e18) + 1e-9:
            continue
        for q in nb[p]:
            nd = 0 if abs(q[0] - p[0]) > 0.1 else 1
            step = math.dist(p, q) + (10.0 if d is not None and nd != d else 0)
            ng = g + step
            if ng < best.get((q, nd), 1e18) - 1e-9:
                best[(q, nd)] = ng
                prev[(q, nd)] = (p, d)
                heapq.heappush(heap, (ng + h(q), ng, q, nd))
    if found is None:
        return _fallback(p0, p1, side0, side1)
    path = [found[0]]
    cur = found
    while cur in prev:
        cur = prev[cur]
        path.append(cur[0])
    path.reverse()
    return _dedupe([p0, a] + path + [b, p1])


def _dedupe(pts):
    out = []
    for p in pts:
        if not out or math.dist(p, out[-1]) > 0.05:
            out.append(p)
    return out


def _fallback(p0, p1, side0, side1):
    if side0 in ("R", "L") and side1 in ("L", "R"):
        chx = (p0[0] + p1[0]) / 2
        return [p0, (chx, p0[1]), (chx, p1[1]), p1]
    chy = (p0[1] + p1[1]) / 2
    return [p0, (p0[0], chy), (p1[0], chy), p1]


def ev_str(ev):
    if not ev:
        return ""
    src = ev.get("source", "")
    loc = ev.get("locator", "")
    q = (ev.get("quote") or "")[:42]
    return f"{src}#{loc}:{q}" if src else q
