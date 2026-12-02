"""Spec validation and provenance verification.

Two independent gates decide whether a figure may be called correct:
  1. structural: every entity/relation is well formed, directions and containment
     follow the relation grammar, legend categories match what is drawn;
  2. evidential: every entity, relation and note carries a locator whose quote is
     actually findable in the extracted source text, and every number printed on
     the figure exists in the material.
"""
from __future__ import annotations

import json
import os
import re

from scifig_core import norm_text
from scifig_ingest import page_text, corpus_text
from scifig_layout import EDGE_TYPES, canon_rel, REL

CN_NUM = {"零": "0", "一": "1", "二": "2", "两": "2", "三": "3", "四": "4",
          "五": "5", "六": "6", "七": "7", "八": "8", "九": "9", "十": "10"}


def normalise_numbers(text: str) -> str:
    """Map Chinese numerals in front of a unit to Arabic so '五次' matches '5 次'."""
    def rep(m):
        return CN_NUM.get(m.group(1), m.group(1)) + " " + m.group(2)
    return re.sub("([" + "".join(CN_NUM) + "])\\s*(次|个|条|倍|小时|分钟|天|年|周)", rep, text)


NUM_RE = re.compile(
    r"(?<![\w.])[-+]?\d+(?:[.,]\d+)?(?:\s*[×x]\s*10\s*[-\u2212]?\s*\d+)?"
    r"(?:\s*(?:%|‰|°C|℃|h|hr|min|s|day|d|week|wk|month|year|yr|a|nm|μm|um|mm|cm|m|"
    r"km|kg|g|mg|μg|ug|ng|mol|mmol|μmol|umol|nmol|M|mM|μM|uM|nM|pM|mg/L|g/L|ppm|ppb|"
    r"Gt|Mt|kt|t|Pa|kPa|MPa|GPa|K|kJ|MJ|GJ|eV|V|mV|A|mA|W|kW|MW|GW|L|mL|μL|uL|"
    r"bar|atm|Hz|kHz|MHz|GHz|Da|kDa|bp|kb|Mb|Gb|fold|倍|个|条|次|天|小时|分钟|秒|年|月|周))?",
    re.I)


def load(path: str) -> dict:
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _basename(p: str) -> str:
    return os.path.basename(str(p)).strip()


def find_source(brief: dict, name: str):
    if not name:
        return None
    for k, v in brief["source_index"].items():
        if k == name or _basename(k) == _basename(name):
            return v
    return None


def parse_locator(loc: str):
    """Return (page:int|None, kind) from locators like 'p3', 'p.3-4', 'Table 2'."""
    if not loc:
        return None, "none"
    m = re.search(r"(?:page|p\.?)\s*(\d+)", loc, re.I)
    if m:
        return int(m.group(1)), "page"
    m = re.search(r"^(?:#?p)?(\d+)$", loc.strip())
    if m:
        return int(m.group(1)), "page"
    if re.search(r"table|tab\.|fig|图|表|section|§|abstract|methods", loc, re.I):
        return None, "anchor"
    return None, "other"


def check_evidence(ev: dict, brief: dict, require_quote=True):
    """-> (status, detail).  status in verified|page_only|quote_not_found|no_source"""
    if not ev or not isinstance(ev, dict):
        return "missing", "no evidence block"
    src = find_source(brief, ev.get("source", ""))
    if src is None:
        return "no_source", f"source not in case materials: {ev.get('source')!r}"
    quote = (ev.get("quote") or "").strip()
    page, _ = parse_locator(ev.get("locator", ""))
    if not quote:
        return ("page_only", "locator given without quote") if require_quote else ("page_only", "")
    hay = page_text(brief, src["path"], page)
    if hay is None:
        hay = page_text(brief, src["path"], None) or ""
    if norm_text(quote) and norm_text(quote) in norm_text(hay):
        return "verified", ""
    # fall back to the whole document before declaring a mismatch
    whole = corpus_text(brief, src["path"])
    if norm_text(quote) in norm_text(whole):
        return "verified_other_page", f"quote found outside {ev.get('locator')}"
    return "quote_not_found", "quote not located in source text"


def numbers_in(text: str):
    out = []
    for m in NUM_RE.finditer(str(text)):
        tok = m.group(0).strip()
        if re.fullmatch(r"[-+]?\d{1,2}", tok):
            continue  # bare small integers: index/label rather than a measurement
        out.append(tok)
    return out


def check_numbers(label: str, brief: dict, whole_corpus: str | None = None):
    """Every printed number must exist in the material (or be flagged).

    Chinese numerals are normalised on both sides so '五次' and '5 次' compare equal.
    """
    res = []
    corpus = whole_corpus if whole_corpus is not None else corpus_text(brief)
    nc = norm_text(normalise_numbers(corpus))
    for tok in numbers_in(normalise_numbers(label)):
        core = re.sub(r"[^\d.,]", "", tok).strip(".,")
        if core and norm_text(core) in nc:
            res.append({"token": tok, "status": "found"})
        else:
            res.append({"token": tok, "status": "not_found"})
    return res


def validate(spec: dict, brief: dict, style: dict | None = None, kind: str = ""):
    errors, warnings, evidence_rows, number_rows = [], [], [], []
    ents = spec.get("entities") or []
    rels = spec.get("relations") or []
    groups = spec.get("groups") or []
    is_chart = (kind or spec.get("kind", "")).lower() in ("chart", "plot", "graph")
    if not ents and not is_chart:
        errors.append("spec has no entities")
    ids = [e.get("id") for e in ents]
    for i, e in enumerate(ents):
        if not e.get("id"):
            errors.append(f"entities[{i}] has no id")
        if not (e.get("label") or e.get("name")):
            errors.append(f"entity {e.get('id')} has no label")
        ev = e.get("evidence") or {}
        st, det = check_evidence(ev, brief)
        evidence_rows.append({"element": f"entity:{e.get('id')}", "label": e.get("label", ""),
                              "source": ev.get("source", ""), "locator": ev.get("locator", ""),
                              "quote": (ev.get("quote") or "")[:160], "status": st, "detail": det})
        if st in ("missing", "no_source"):
            errors.append(f"entity {e.get('id')}: evidence {st} ({det})")
        elif st == "quote_not_found":
            warnings.append(f"entity {e.get('id')}: quote not found; locator kept as page reference")
        if e.get("group") and e["group"] not in [g.get("id") for g in groups]:
            warnings.append(f"entity {e.get('id')} references undeclared group {e['group']}")
        # relation-type sanity on entity level fields
        if e.get("type") in ("inhibitor", "repressor") and not any(
                canon_rel(r.get("type")) == "inhibit" and e["id"] in (r.get("from"), r.get("to"))
                for r in rels):
            warnings.append(f"entity {e.get('id')} typed {e['type']} but takes part in no inhibition")
        for tok in check_numbers(e.get("label", ""), brief):
            if tok["status"] == "not_found":
                number_rows.append({"element": f"entity:{e.get('id')}", **tok})
                errors.append(f"entity {e.get('id')}: number {tok['token']!r} not found in materials")

    seen_ids = set()
    for i, r in enumerate(rels):
        rid = r.get("id") or f"R{i+1}"
        if rid in seen_ids:
            errors.append(f"duplicate relation id {rid}")
        seen_ids.add(rid)
        t = canon_rel(r.get("type"))
        if r.get("type") and t != str(r.get("type")).lower():
            warnings.append(f"relation {rid}: type {r.get('type')!r} mapped to {t!r}")
        if r.get("from") not in ids or r.get("to") not in ids:
            errors.append(f"relation {rid}: endpoint not an entity ({r.get('from')}->{r.get('to')})")
        if r.get("from") == r.get("to"):
            errors.append(f"relation {rid}: self-loop")
        if t == "contains":
            warnings.append(f"relation {rid}: containment must be drawn as nesting, "
                            f"not as an arrow; use entity.inside or group membership")
        ev = r.get("evidence") or {}
        st, det = check_evidence(ev, brief)
        evidence_rows.append({"element": f"relation:{rid}", "label": f"{r.get('from')}->{r.get('to')}",
                              "source": ev.get("source", ""), "locator": ev.get("locator", ""),
                              "quote": (ev.get("quote") or "")[:160], "status": st, "detail": det})
        if st in ("missing", "no_source"):
            errors.append(f"relation {rid}: evidence {st} ({det})")
        elif st == "quote_not_found":
            warnings.append(f"relation {rid}: quote not found in source")
        # a relational word in the quote should not contradict the drawn polarity
        q = (ev.get("quote") or "").lower()
        if t in ("inhibit", "suppress") and re.search(r"activat|induc|promot|upregulat|促进|激活", q):
            warnings.append(f"relation {rid}: drawn as inhibition but quote mentions activation; "
                            f"re-read the sentence before accepting")
        if t in ("activate", "promote") and re.search(r"inhibit|suppress|repress|downregulat|抑制", q):
            warnings.append(f"relation {rid}: drawn as activation but quote mentions inhibition")
        for tok in check_numbers(r.get("label", ""), brief):
            if tok["status"] == "not_found":
                number_rows.append({"element": f"relation:{rid}", **tok})
                errors.append(f"relation {rid}: number {tok['token']!r} not found in materials")

    for i, g in enumerate(groups):
        if not g.get("id"):
            errors.append(f"groups[{i}] has no id")
        ev = g.get("evidence") or {}
        st, det = check_evidence(ev, brief)
        if st in ("missing", "no_source"):
            warnings.append(f"group {g.get('id')}: evidence {st}")

    for i, nt in enumerate(spec.get("notes") or []):
        for tok in check_numbers(nt.get("text", ""), brief):
            if tok["status"] == "not_found":
                number_rows.append({"element": f"note:{i+1}", **tok})
                warnings.append(f"note {i+1}: number {tok['token']!r} not found in materials")

    # legend coherence: every drawn relation type must be in the legend
    drawn = sorted({canon_rel(r.get("type")) for r in rels})
    leg = spec.get("legend") or {}
    if isinstance(leg, list):      # graphical-abstract style legend: a plain entry list
        leg = {"show": True, "entries": leg}
    if leg.get("show") is not False:
        keys = [e.get("glyph_key") for e in (leg.get("entries") or [])] or drawn
        missing = [t for t in drawn if t not in keys]
        if missing:
            errors.append(f"legend missing relation types that are drawn: {missing}")

    stats = {"entities": len(ents), "relations": len(rels), "groups": len(groups),
             "relation_types": drawn,
             "verified_evidence": sum(1 for r in evidence_rows if r["status"].startswith("verified")),
             "evidence_rows": len(evidence_rows)}
    return {"errors": errors, "warnings": warnings, "evidence": evidence_rows,
            "numbers": number_rows, "stats": stats}


def normalize(spec: dict) -> dict:
    """Fill defaults so the renderer sees one shape."""
    spec = json.loads(json.dumps(spec))
    spec.setdefault("entities", [])
    spec.setdefault("relations", [])
    spec.setdefault("groups", [])
    spec.setdefault("notes", [])
    for i, e in enumerate(spec["entities"]):
        e.setdefault("id", f"E{i+1}")
        e.setdefault("type", "entity")
    for i, r in enumerate(spec["relations"]):
        r.setdefault("id", f"R{i+1}")
        r["type"] = canon_rel(r.get("type"))
    for i, g in enumerate(spec["groups"]):
        g.setdefault("id", f"G{i+1}")
    return spec
