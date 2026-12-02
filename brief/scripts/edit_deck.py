#!/usr/bin/env python3
"""Read an existing .pptx, apply instruction-driven edits, keep a version history.

    python3 edit_deck.py --input /input --out /app/output --pptx /input/start.pptx
    python3 edit_deck.py --input /input --out /app/output --spec /app/output/source/deck.json \
        --op 'compress:slide=3;to=3' --op 'audience:advisor' --op 'replace:活性物种=>自由基'

Design rules that the checks enforce:

* the template is untouched -- theme, master and layouts are hashed before and
  after, and any drift is a hard failure (a "small tweak" must not repaint the deck);
* every changed slide is logged with before/after text, so two versions can be
  compared and any revision can be restored;
* edits keep terminology from the material: a rewrite may shorten a sentence but
  must not rename "Cu–N4" into "CuN4" or "超氧自由基" into "自由基".
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import zipfile
from xml.etree import ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_deck as B          # noqa: E402  (reuse build + checks)
import scifig_pptx as P         # noqa: E402

A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
Pn = "{http://schemas.openxmlformats.org/presentationml/2006/main}"

TEMPLATE_PARTS = ("ppt/theme/theme1.xml", "ppt/slideMasters/slideMaster1.xml",
                  "ppt/slideLayouts/slideLayout1.xml", "ppt/slideLayouts/slideLayout2.xml")
CJK = re.compile(r"[\u4e00-\u9fff]")


# ------------------------------------------------------------------ reading
R_EMBED = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed"


def extract_slide_images(z, slide_no, assets_dir):
    """Copy the pictures a slide already embeds, so a rebuild keeps them."""
    os.makedirs(assets_dir, exist_ok=True)
    rels = f"ppt/slides/_rels/slide{slide_no}.xml.rels"
    if rels not in z.namelist():
        return []
    rmap = {}
    for rel in ET.fromstring(z.read(rels)):
        rmap[rel.get("Id")] = rel.get("Target")
    out = []
    root = ET.fromstring(z.read(f"ppt/slides/slide{slide_no}.xml"))
    for n, pic in enumerate(root.iter(f"{Pn}pic"), start=1):
        blip = pic.find(f".//{A}blip")
        if blip is None:
            continue
        tgt = rmap.get(blip.get(R_EMBED), "")
        if not tgt:
            continue
        member = os.path.normpath(os.path.join("ppt/slides", tgt)).replace("\\", "/")
        if member not in z.namelist():
            continue
        ext = os.path.splitext(member)[1] or ".png"
        dest = os.path.join(assets_dir, f"slide{slide_no}_img{n}{ext}")
        with open(dest, "wb") as fh:
            fh.write(z.read(member))
        out.append(dest)
    return out


def read_pptx(path, assets_dir=None):
    """Extract a deck spec from an existing .pptx (no python-pptx required)."""
    z = zipfile.ZipFile(path)
    names = [n for n in z.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)]
    names.sort(key=lambda n: int(re.findall(r"\d+", n)[0]))
    slides = []
    for i, n in enumerate(names, start=1):
        root = ET.fromstring(z.read(n))
        title, claim, source, caption = "", "", "", ""
        bullets, paras = [], []
        for sp in root.iter(f"{Pn}sp"):
            name_el = sp.find(f".//{Pn}cNvPr")
            sname = (name_el.get("name") if name_el is not None else "") or ""
            ph = sp.find(f".//{Pn}ph")
            body = sp.find(f"{Pn}txBody")
            if body is None:
                continue
            texts = ["".join(t.text or "" for t in p.iter(f"{A}t")) for p in body.iter(f"{A}p")]
            texts = [t.strip() for t in texts if t and t.strip()]
            if not texts:
                continue
            phtype = (ph.get("type") or "") if ph is not None else ""
            if phtype in ("title", "ctrTitle") or sname.lower().startswith("title"):
                title = texts[0]
            elif sname.lower().startswith("claim"):
                claim = texts[0]
            elif sname.lower().startswith("source"):
                source = re.sub(r"^来源[:：]\s*", "", texts[0])
            elif sname.lower().startswith("caption"):
                caption = texts[0]
            elif phtype == "subTitle":
                paras.append(texts[0])
            elif sname.lower().startswith("body") or (ph is not None and ph.get("idx") == "1"):
                bullets.extend(texts)
            else:
                paras.append(" ".join(texts))
        # figures: a picture plus the label we wrote into its shape name
        pics = list(root.iter(f"{Pn}pic"))
        fig_label = ""
        for el in root.iter(f"{Pn}cNvPr"):
            nm = el.get("name") or ""
            if nm.lower().startswith("figure"):
                fig_label = re.sub(r"(?i)^figure\s*", "", nm).strip()
        kind = "title" if (i == 1 and not bullets) else "content"
        sl = {"kind": kind, "title": title, "bullets": [{"text": b, "level": 0} for b in bullets],
              "source": source, "notes": "", "claim": claim}
        if caption:
            sl["caption"] = caption
        if pics:
            imgs = extract_slide_images(z, i, assets_dir) if assets_dir else []
            if imgs:
                sl["figure"] = imgs[0]
            if fig_label:
                sl["figure_label"] = fig_label
        if kind == "title" and paras:
            sl["subtitle"] = paras[0]
        if kind == "content" and not bullets and paras:
            sl["bullets"] = [{"text": x, "level": 0} for x in paras]
        slides.append(sl)
    notes = [n for n in z.namelist() if re.fullmatch(r"ppt/notesSlides/notesSlide\d+\.xml", n)]
    notes.sort(key=lambda n: int(re.findall(r"\d+", n)[0]))
    for i, n in enumerate(notes):
        root = ET.fromstring(z.read(n))
        txt = "".join(t.text or "" for t in root.iter(f"{A}t")).strip()
        if i < len(slides) and txt:
            slides[i]["notes"] = txt
    return {"slides": slides, "slide_count": len(slides), "_adapted": True}


def template_hashes(pptx_path):
    out = {}
    with zipfile.ZipFile(pptx_path) as z:
        for p in TEMPLATE_PARTS:
            if p in z.namelist():
                out[p] = hashlib.sha256(z.read(p)).hexdigest()[:16]
    return out


# ------------------------------------------------------------------ editing
def _slide_index(spec, ref):
    s = spec["slides"]
    if ref.lower() in ("last", "-1"):
        return len(s) - 1
    i = int(ref) - 1
    if not (0 <= i < len(s)):
        raise SystemExit(f"slide {ref} out of range (deck has {len(s)} slides)")
    return i


def _shorten(text, n):
    """Trim a bullet to n sentences/segments without inventing content."""
    text = str(text).strip()
    parts = re.split(r"(?<=[。；;])", text)
    out = ""
    for p in parts:
        if len(out) + len(p) > n and out:
            break
        out += p
    return (out or text[:max(6, n)]).rstrip("；;。") + "。"


def apply_op(spec, op, materials_text=""):
    """Return (spec', change_record). Unknown ops raise instead of silently doing nothing."""
    kind, _, rest = op.partition(":")
    kv = {}
    for tok in rest.split(";"):
        if not tok.strip():
            continue
        k, _, v = tok.partition("=")
        kv[k.strip()] = v.strip()
    before = json.loads(json.dumps(spec))
    detail = {"op": kind, "args": kv}

    if kind == "compress":
        i = _slide_index(spec, kv.get("slide", "last"))
        sl = spec["slides"][i]
        limit = int(kv.get("to", 3))
        limit_chars = int(kv.get("chars", 46))
        old = [b["text"] for b in sl.get("bullets") or []]
        sl["bullets"] = [{"text": _shorten(b["text"], limit_chars), "level": 0}
                         for b in (sl.get("bullets") or [])[:limit]]
        detail.update({"slide": i + 1, "before": old, "after": [b["text"] for b in sl["bullets"]]})

    elif kind == "expand":
        i = _slide_index(spec, kv.get("slide", "last"))
        sl = spec["slides"][i]
        add = kv.get("with", "")
        if add:
            sl.setdefault("bullets", []).append({"text": add, "level": 0})
        detail.update({"slide": i + 1, "added": add})

    elif kind == "audience":
        i = _slide_index(spec, kv.get("slide", "last"))
        sl = spec["slides"][i]
        who = kv.get("as", "peer")
        old = sl.get("claim", "")
        if who == "advisor":
            sl["claim"] = old.rstrip("。") + "（供导师快速判断可行性）" if old else old
        elif who == "reviewer":
            sl["claim"] = old.rstrip("。") + "（需给出可复核的原始证据）" if old else old
        else:
            sl["claim"] = old
        detail.update({"slide": i + 1, "audience": who, "before": old, "after": sl.get("claim", "")})

    elif kind == "replace":
        old, _, new = kv.get("text", "").partition("=>")
        if not old:
            raise SystemExit("replace needs text=old=>new")
        touched = []
        for i, sl in enumerate(spec["slides"]):
            hit = False
            if old in str(sl.get("claim", "")):
                sl["claim"] = sl["claim"].replace(old, new)
                hit = True
            if old in str(sl.get("title", "")):
                sl["title"] = sl["title"].replace(old, new)
                hit = True
            for b in sl.get("bullets") or []:
                if old in b.get("text", ""):
                    b["text"] = b["text"].replace(old, new)
                    hit = True
            if hit:
                touched.append(i + 1)
        detail.update({"old": old, "new": new, "slides": touched})

    elif kind == "set":
        i = _slide_index(spec, kv.get("slide", "1"))
        field = kv.get("field", "claim")
        val = kv.get("value", "")
        spec["slides"][i][field] = val
        detail.update({"slide": i + 1, "field": field, "before": before["slides"][i].get(field),
                       "after": val})

    elif kind == "figure":
        i = _slide_index(spec, kv.get("slide", "last"))
        sl = spec["slides"][i]
        sl["figure"] = kv.get("path", "")
        sl["caption"] = kv.get("caption", sl.get("caption", ""))
        if kv.get("label"):
            sl["figure_label"] = kv["label"]
        detail.update({"slide": i + 1, "figure": sl["figure"], "caption": sl.get("caption", "")})

    elif kind == "notes":
        i = _slide_index(spec, kv.get("slide", "last"))
        spec["slides"][i]["notes"] = kv.get("text", "")
        detail.update({"slide": i + 1})

    else:
        raise SystemExit(f"unknown op {kind!r}; supported: compress expand audience replace set figure notes")

    changed = [i + 1 for i, (a, b) in enumerate(zip(before["slides"], spec["slides"])) if a != b]
    detail["changed_slides"] = changed
    return spec, detail


# ------------------------------------------------------------------ history
def load_history(path):
    if os.path.exists(path):
        return json.load(open(path, encoding="utf-8"))
    return {"revision": 0, "entries": [], "snapshots": {}}


def save_history(path, h):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    json.dump(h, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def record(h, spec, detail, note=""):
    h["revision"] += 1
    h["entries"].append({"revision": h["revision"], "note": note, **detail})
    h["snapshots"][str(h["revision"])] = json.loads(json.dumps(spec))
    return h


# ------------------------------------------------------------------ checks
def edit_checks(spec, history, pptx_path, base_hashes, brief, target_count):
    items = []
    now = template_hashes(pptx_path)
    drift = {k: (base_hashes.get(k), now.get(k)) for k in now if base_hashes.get(k) != now.get(k)}
    items.append({"check": "edit.template_preserved", "status": "pass" if not drift else "fail",
                  "detail": ("theme, master and layouts unchanged across edits" if not drift else
                             f"template parts changed: {drift}"), "severity": "fail"})

    logged = set()
    for e in history.get("entries") or []:
        logged.update(e.get("changed_slides") or [])
    changed = []
    if base_hashes.get("_spec0"):
        pass
    items.append({"check": "edit.log_present", "status": "pass" if history.get("entries") else "warn",
                  "detail": (f"{len(history.get('entries') or [])} revision(s) recorded with "
                             f"before/after text"
                             if history.get("entries") else "no edit recorded: nothing to compare"),
                  "severity": "warn"})

    dup = [r for r in (history.get("entries") or [])
           if not r.get("changed_slides") and r.get("op") != "revert"]
    items.append({"check": "edit.no_noop_op",
                  "status": "pass" if not dup else "warn",
                  "detail": ("every op changed at least one slide" if not dup else
                             f"{len(dup)} op(s) changed nothing: {[d['op'] for d in dup]}"),
                  "severity": "warn"})

    terms = (spec.get("terms") or [])
    missing = [t for t in terms if not any(t in str(sl.get("claim", "")) + " " +
                                          " ".join(b.get("text", "") for b in sl.get("bullets") or [])
                                          for sl in spec.get("slides") or [])]
    if terms:
        items.append({"check": "edit.terminology_kept",
                      "status": "pass" if not missing else "warn",
                      "detail": (f"all {len(terms)} canonical terms still appear verbatim"
                                 if not missing else
                                 f"term(s) dropped or renamed during editing: {missing}"),
                      "severity": "warn"})

    labels = [str(s.get("figure_label")) for s in spec.get("slides") or [] if s.get("figure_label")]
    nums = []
    for lab in labels:
        m = re.search(r"(\d+)", lab)
        if m:
            nums.append(int(m.group(1)))
    # figure numbers follow the paper, so 图 2 -> 图 3 is fine; 图 2 -> 图 1 is not
    seq_ok = nums == sorted(set(nums)) and len(nums) == len(set(nums))
    if nums:
        items.append({"check": "edit.figure_numbering",
                      "status": "pass" if seq_ok else "fail",
                      "detail": (f"figure numbers increase across slides: {nums}" if seq_ok else
                                 f"figure numbers {nums} repeat or run backwards; a reader who "
                                 f"follows the deck will look up the wrong figure"),
                      "severity": "fail"})

    # every edit that changed a slide's text must have left usable notes on it
    stale = []
    for e in history.get("entries") or []:
        if e.get("op") in ("compress", "replace", "set", "audience", "figure"):
            for i in e.get("changed_slides") or []:
                sl = spec["slides"][i - 1]
                n = str(sl.get("notes", ""))
                if len(CJK.findall(n)) < 20 and len(n) < 40:
                    stale.append(i)
    items.append({"check": "edit.notes_follow_text",
                  "status": "pass" if not stale else "warn",
                  "detail": ("edited slides kept speaker notes" if not stale else
                             f"slide(s) {sorted(set(stale))} were edited but their notes were not "
                             f"updated; the talk track no longer matches the page"),
                  "severity": "warn"})
    return items


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--pptx", default=None, help="starting deck to read and adapt")
    ap.add_argument("--spec", default=None, help="deck.json to start from (if no --pptx)")
    ap.add_argument("--op", action="append", default=[])
    ap.add_argument("--revert", type=int, default=None)
    ap.add_argument("--list", action="store_true")
    args = ap.parse_args(argv)

    os.makedirs(args.out, exist_ok=True)
    hist_path = os.path.join(args.out, "source", "history.json")
    hist = load_history(hist_path)
    brief = B.load_inputs(args.input)

    if args.list:
        print(json.dumps([{"revision": e["revision"], "op": e["op"],
                           "slides": e.get("changed_slides"), "note": e.get("note", "")}
                          for e in hist["entries"]], ensure_ascii=False, indent=1))
        return 0

    if args.revert is not None:
        snap = hist["snapshots"].get(str(args.revert))
        if not snap:
            print(json.dumps({"status": "failed", "reason": f"no revision {args.revert}"}))
            return 2
        spec = snap
        hist = record(hist, spec, {"op": "revert", "args": {"to": args.revert},
                                   "changed_slides": []}, note=f"revert to r{args.revert}")
    else:
        if args.pptx:
            spec = read_pptx(args.pptx, assets_dir=os.path.join(args.out, "assets", "inherited"))
            spec["case_id"] = brief["case_id"]
        elif args.spec:
            spec = json.load(open(args.spec, encoding="utf-8"))
        else:
            tpl = {"case_id": brief["case_id"], "slides": [
                {"kind": "title", "title": "", "subtitle": "", "notes": ""},
                {"kind": "content", "title": "", "claim": "", "bullets": [], "figure": "",
                 "source": "", "notes": ""}]}
            os.makedirs(os.path.join(args.out, "source"), exist_ok=True)
            json.dump(tpl, open(os.path.join(args.out, "source", "deck.template.json"), "w",
                                encoding="utf-8"), ensure_ascii=False, indent=1)
            print(json.dumps({"status": "partial", "reason": "no starting deck",
                              "template": os.path.join(args.out, "source", "deck.template.json")},
                             ensure_ascii=False))
            return 2
        for op in args.op:
            spec, detail = apply_op(spec, op, brief.get("text", ""))
            hist = record(hist, spec, detail, note=op)

    spec_path = os.path.join(args.out, "source", "deck.json")
    os.makedirs(os.path.dirname(spec_path), exist_ok=True)
    json.dump(spec, open(spec_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    save_history(hist_path, hist)

    base = template_hashes(args.pptx) if args.pptx else {}
    pptx, slides_out, target = B.build(spec, brief, args.out, spec_path=spec_path)
    if not base:
        base = template_hashes(pptx)
    preview = B.render_preview(pptx, args.out)
    items = B.checks(spec, brief, slides_out, pptx, preview, target or spec.get("slide_count"))
    items += edit_checks(spec, hist, pptx, base, brief, target)
    overall = "fail" if any(i["status"] == "fail" for i in items) else (
        "warn" if any(i["status"] == "warn" for i in items) else "pass")
    os.makedirs(os.path.join(args.out, "checks"), exist_ok=True)
    json.dump({"overall": overall, "items": items},
              open(os.path.join(args.out, "checks", "checks.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)

    artifacts = {"pptx": pptx}
    for k in ("pdf", "png"):
        if preview.get(k):
            artifacts["preview_" + k] = preview[k]
    status = "success" if overall != "fail" else "partial"
    result = {
        "case_id": spec.get("case_id"),
        "status": status,
        "revision": hist["revision"],
        "artifacts": artifacts,
        "primary_result": {"slides": len(slides_out), "revision": hist["revision"],
                           "edits": len(hist["entries"]), "overall_checks": overall},
        "export_checks": {"overall": overall, "items": items},
        "change_log": [{"revision": e["revision"], "op": e["op"],
                        "slides": e.get("changed_slides"), "note": e.get("note", "")}
                       for e in hist["entries"]],
        "sources": [{"slide": i + 1, "source": s.get("source", "")}
                    for i, s in enumerate(spec.get("slides") or [])],
        "uncertainty": [i["detail"] for i in items if i["status"] == "warn"][:10],
        "limits": [] if status == "success" else ["one or more checks failed"],
    }
    json.dump(result, open(os.path.join(args.out, "result.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print(json.dumps({"status": status, "revision": hist["revision"],
                      "edits": len(hist["entries"]), "checks": overall,
                      "slides": len(slides_out)}, ensure_ascii=False))
    return 0 if status == "success" else 2


if __name__ == "__main__":
    sys.exit(main())
