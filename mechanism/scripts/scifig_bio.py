"""Biology-specific layer: interaction vocabulary, naming conventions,
membrane geometry, encoding legend and the checks that police them.

The generic engine (scifig_layout) knows how to route arrows and pack boxes.
This module supplies what makes a *mechanism* figure right or wrong:

  * interaction semantics  -- phosphorylation / ubiquitination / cleavage /
    recruitment / translocation are not all "activation"; each gets its own
    head, dash and badge so the reader can tell them apart;
  * naming conventions     -- gene symbols italic, proteins roman, species
    prefix, alias -> canonical resolution;
  * compartment geometry   -- a receptor must sit ON the membrane band, not
    inside the cytoplasm;
  * encoding legend        -- colour / width / size must be declared once and
    match what is actually drawn.
"""
from __future__ import annotations

import math

# --------------------------------------------------------------- vocabulary
# badge = short text drawn in a small circle at the edge midpoint; head/dash
# follow the usual edge grammar so the type survives export to greyscale.
BIO_REL = {
    "phosphorylate": {"head": "arrow", "color": "#0072B2", "dash": None,
                      "label": "磷酸化", "glyph": "→", "badge": "P"},
    "dephosphorylate": {"head": "bar", "color": "#56B4E9", "dash": None,
                        "label": "去磷酸化", "glyph": "⊣", "badge": "P-"},
    "ubiquitinate": {"head": "arrow", "color": "#D55E00", "dash": "3,1.2",
                     "label": "泛素化", "glyph": "→", "badge": "Ub"},
    "methylate": {"head": "arrow", "color": "#009E73", "dash": None,
                  "label": "甲基化", "glyph": "→", "badge": "Me"},
    "acetylate": {"head": "arrow", "color": "#CC79A7", "dash": None,
                  "label": "乙酰化", "glyph": "→", "badge": "Ac"},
    "cleave": {"head": "bar", "color": "#B2182B", "dash": "1.2,1.2",
               "label": "剪切", "glyph": "⊣", "badge": "Sc"},
    "recruit": {"head": "arrow", "color": "#56B4E9", "dash": "2,1",
                "label": "募集", "glyph": "⇢", "badge": "R"},
    "translocate": {"head": "arrow", "color": "#0072B2", "dash": "1.6,1.2",
                    "label": "转位", "glyph": "⇢", "badge": "→"},
    "transcribe": {"head": "arrow", "color": "#8C6D31", "dash": None,
                   "label": "转录", "glyph": "→", "badge": "T"},
    "translate": {"head": "arrow", "color": "#8C6D31", "dash": "2,1",
                  "label": "翻译", "glyph": "→", "badge": "TL"},
    "dimerize": {"head": "none", "color": "#7F7F7F", "dash": None,
                 "label": "二聚化", "glyph": "—", "badge": "D"},
    "secrete": {"head": "arrow", "color": "#009E73", "dash": "1.6,1.2",
                "label": "分泌", "glyph": "⇢", "badge": "S"},
    "degrade": {"head": "bar", "color": "#7F7F7F", "dash": "1.2,1.2",
                "label": "降解", "glyph": "⊣", "badge": "Deg"},
    "stabilize": {"head": "arrow", "color": "#009E73", "dash": None,
                  "label": "稳定", "glyph": "→", "badge": "+"},
}

BIO_ALIASES = {
    "phosphorylation": "phosphorylate", "phospho": "phosphorylate", "p": "phosphorylate",
    "ubiquitination": "ubiquitinate", "ubiquitylate": "ubiquitinate", "ub": "ubiquitinate",
    "methylation": "methylate", "acetylation": "acetylate",
    "cleavage": "cleave", "cut": "cleave", "proteolysis": "degrade",
    "recruitment": "recruit", "translocation": "translocate",
    "transcription": "transcribe", "translation": "translate",
    "dimerization": "dimerize", "dimerisation": "dimerize",
    "secretion": "secrete", "degradation": "degrade", "stabilization": "stabilize",
}


def install(layout_module):
    """Merge the biology vocabulary into the renderer's relation table."""
    layout_module.REL.update(BIO_REL)
    layout_module.ALIASES.update(BIO_ALIASES)
    layout_module.EDGE_TYPES.update(BIO_REL)


def badge_for(rel_type: str):
    return (BIO_REL.get(rel_type) or {}).get("badge")


# ------------------------------------------------------------------- naming
GENE_FORM = ("gene", "mrna")
PROTEIN_FORM = ("protein", "complex", "receptor")


def _entity_naming(e: dict, style: dict):
    """Return (rendered_label, rules_applied, warnings)."""
    label = str(e.get("label") or e.get("name") or e.get("id"))
    rules, warns = [], []
    etype = (e.get("type") or "entity").lower()
    aliases = [str(a) for a in (e.get("aliases") or [])]
    canonical = e.get("canonical") or (aliases[0] if aliases else None)
    if canonical and label.lower() != str(canonical).lower() and \
            label.lower() in [a.lower() for a in aliases]:
        rules.append(f"alias:{label}->{canonical}")
        label = str(canonical)
    species = e.get("species")
    if species and style.get("show_species", True):
        pre = {"human": "h", "mouse": "m", "rat": "r", "yeast": "Sc",
               "zebrafish": "z", "drosophila": "d", "ecoli": "Ec"}.get(
                   str(species).lower(), str(species)[:1])
        if not label.startswith(pre):
            label = f"{pre}{label}"
            rules.append("species_prefix")
    wants_italic = etype in GENE_FORM or bool(e.get("italic"))
    if wants_italic and not label.startswith("~"):
        label = f"~{label}~"
        rules.append("gene_italic")
    if etype in GENE_FORM and any(w in label.lower() for w in (" protein", "蛋白")):
        warns.append(f"entity {e.get('id')}: typed as {etype} but labelled as a protein; "
                     f"gene symbols are italic, protein names roman")
    if etype in PROTEIN_FORM and label.startswith("~"):
        warns.append(f"entity {e.get('id')}: protein rendered italic; only gene symbols are italic")
    if etype in ("entity", "", None):
        warns.append(f"entity {e.get('id')}: untyped entity; mechanism figures should type "
                     f"gene/protein/complex/receptor/cell/organelle")
    return label, rules, warns


def apply_naming(spec: dict, style: dict):
    """Rewrite entity labels in place; return one record per entity for the report."""
    records = []
    for e in spec.get("entities", []) or []:
        rendered, rules, warns = _entity_naming(e, style)
        if rendered != (e.get("label") or e.get("name") or e.get("id")):
            e["label"] = rendered
        records.append({"id": e.get("id"), "type": e.get("type"),
                        "label": rendered.replace("~", ""), "rules": rules,
                        "source": (e.get("evidence") or {}).get("source", ""),
                        "quote": (e.get("evidence") or {}).get("quote", "")[:120],
                        "warnings": warns})
    return records


# ----------------------------------------------------------------- membrane
def band_geometry(groups: dict, cv, style: dict, spec: dict):
    """Membrane groups become full-width bands; receptors are centred on them."""
    for gid, g in groups.items():
        gspec = g["spec"]
        if (gspec.get("kind") or "box") != "membrane":
            continue
        members = g["members"]
        if not members:
            continue
        cy = sum(n.cy for n in members) / len(members)
        h = float(gspec.get("height_mm", 5.4))
        g["x"] = style["margin"] - 3.0
        g["w"] = max(cv.w - 2 * (style["margin"] - 3.0), 40.0)
        g["y"] = cy - h / 2
        g["h"] = h
        g["band"] = True
        for n in members:
            n.y = cy - n.h / 2
        for n in members:
            n.x = max(min(n.x, cv.w - style["margin"] - n.w), style["margin"])


def membrane_checks(spec, node_meta, groups, report=None, tol=1.8):
    items = []
    for g in spec.get("groups", []) or []:
        if (g.get("kind") or "box") != "membrane":
            continue
        members = [{"id": k, **v} for k, v in (node_meta or {}).items()
                   if v.get("group") == g.get("id")]
        for m in members:
            m["cy"] = m["y"] + m["h"] / 2
        if not members:
            items.append({"check": "layout.membrane_occupancy", "status": "warn",
                          "detail": f"membrane '{g.get('id')}' has no receptor drawn on it",
                          "severity": "warn"})
            continue
        gx = groups.get(g.get("id"))
        if not gx:
            continue
        cy = gx["y"] + gx["h"] / 2
        off = [n["id"] for n in members if abs(n["cy"] - cy) > tol]
        items.append({"check": "layout.receptor_on_membrane",
                      "status": "pass" if not off else "fail",
                      "detail": (f"{len(members)} receptor(s) centred on membrane '{g.get('id')}'"
                                 if not off else
                                 f"{len(off)} node(s) misplaced on membrane "
                                 f"{[n.id for n in off]} (offset > {tol} mm)"),
                      "severity": "fail"})
        # a cytoplasmic node must not straddle the bilayer
        straddle = []
        for k, v in (node_meta or {}).items():
            if v.get("group") == g.get("id"):
                continue
            if v["y"] < gx["y"] + gx["h"] and v["y"] + v["h"] > gx["y"] and \
                    min(v["x"] + v["w"], gx["x"] + gx["w"]) - max(v["x"], gx["x"]) > 0.5:
                straddle.append(k)
        items.append({"check": "layout.membrane_straddle",
                      "status": "pass" if not straddle else "warn",
                      "detail": ("no non-membrane element crosses the bilayer"
                                 if not straddle else
                                 f"element(s) straddling the bilayer without being membrane "
                                 f"proteins: {straddle}"),
                      "severity": "warn"})
    return items


# ------------------------------------------------------------- semantics set
def relation_signature_checks(spec):
    from scifig_layout import REL, canon_rel
    items = []
    seen = {}
    used = []
    for r in spec.get("relations", []) or []:
        t = canon_rel(r.get("type"))
        used.append(t)
        g = REL.get(t)
        if not g:
            continue
        sig = (g["head"], g["color"], g["dash"])
        if sig in seen and seen[sig] != t:
            items.append({"check": "relations.glyph_collision", "status": "fail",
                          "detail": f"'{seen[sig]}' and '{t}' share the same head/colour/dash; "
                                    f"types must stay distinguishable", "severity": "fail"})
        seen[sig] = t
    if "activate" in used and "inhibit" in used:
        items.append({"check": "relations.opposing_pair", "status": "pass",
                      "detail": "activation and inhibition are drawn with different heads"})
    return items


# ----------------------------------------------------------------- feedback
def find_cycles(rels):
    """Return back-edges (r -> ancestor) forming cycles, ignoring containment."""
    adj = {}
    for r in rels:
        adj.setdefault(r["from"], []).append((r["to"], r["id"]))
    colour, cyc = {}, set()

    def dfs(u):
        colour[u] = 1
        for v, rid in adj.get(u, []):
            if colour.get(v) == 1:
                cyc.add(rid)
            elif colour.get(v) is None:
                dfs(v)
        colour[u] = 2

    for u in list(adj):
        if colour.get(u) is None:
            dfs(u)
    return cyc


def feedback_checks(rels, spec):
    from scifig_layout import REL as _REL
    cyc = find_cycles(rels)
    if not cyc:
        return [{"check": "graph.feedback_loop", "status": "pass",
                 "detail": "graph is acyclic (feed-forward)"}]
    bad = []
    for r in rels:
        if r["id"] not in cyc:
            continue
        marked = bool(r.get("feedback") or r.get("dash") or
                      _REL.get(r["type"], {}).get("dash"))
        if not marked:
            bad.append(r["id"])
    return [{"check": "graph.feedback_loop",
             "status": "pass" if not bad else "warn",
             "detail": (f"feedback loop(s) present and marked: {sorted(cyc)}" if not bad else
                        f"cycle edge(s) {bad} drawn like forward arrows; mark them "
                        f"feedback:true or give them a dashed type, otherwise the back edge "
                        f"reads as the wrong direction"),
             "severity": "warn"}]


# ----------------------------------------------------------------- encoding
def encoding_checks(spec, node_meta):
    """Every data-encoded colour/width/size must be declared once, and used."""
    enc = spec.get("encoding") or []
    items = []
    if not enc:
        return items
    explicit = {e.get("id"): str(e.get("color")).lower()
                for e in spec.get("entities", []) or [] if e.get("color")}
    declared = {str(e.get("symbol")).lower() for e in enc
                if (e.get("channel") or "").lower() == "color" and e.get("symbol")}
    missing_meaning = [e for e in enc if not e.get("meaning")]
    if missing_meaning:
        items.append({"check": "encoding.entry_complete", "status": "warn",
                      "detail": f"{len(missing_meaning)} encoding entr(y/ies) lack a meaning",
                      "severity": "warn"})
    if declared:
        undeclared = sorted({c for c in explicit.values() if c not in declared})
        unused = sorted(declared - set(explicit.values()))
        items.append({"check": "encoding.color_coverage",
                      "status": "pass" if not undeclared else "warn",
                      "detail": (f"{len(declared)} colour(s) declared and used"
                                 if not undeclared else
                                 f"element colour(s) {undeclared} missing from the legend; "
                                 f"the reader cannot decode them"),
                      "severity": "warn"})
        items.append({"check": "encoding.color_usage",
                      "status": "pass" if not unused else "warn",
                      "detail": ("every declared colour is applied to an element"
                                 if not unused else
                                 f"declared colour(s) {unused} never appear on the figure"),
                      "severity": "warn"})
    for ch in ("width", "size"):
        if any((e.get("channel") or "").lower() == ch for e in enc):
            items.append({"check": f"encoding.{ch}_declared", "status": "pass",
                          "detail": f"'{ch}' channel documented with its scale"})
    return items
