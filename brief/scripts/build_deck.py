#!/usr/bin/env python3
"""Build an academic deck from a paper: /input -> editable .pptx + preview + checks.

    python3 build_deck.py --input /input --out /app/output [--spec deck.json]

One claim per slide, every claim carrying a source locator, a figure where the
paper has one, and speaker notes that add talk-track instead of repeating the
bullet text.  The .pptx is written by scifig_pptx (no python-pptx needed) and
then rendered through LibreOffice when it is available, so the preview is
evidence that the file really opens.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import subprocess
import sys
import zipfile

import scifig_pptx as P

EMU_CM = 360000
CM = lambda v: int(round(float(v) * EMU_CM))  # noqa: E731

SLIDE_W_CM, SLIDE_H_CM = 33.867, 19.05
CJK = re.compile(r"[\u4e00-\u9fff]")
NUM = re.compile(r"\d+(?:\.\d+)?")


# ------------------------------------------------------------------ helpers
def load_inputs(in_dir):
    brief = {"case_id": "case", "materials": [], "task": ""}
    for name in ("case.json",):
        p = os.path.join(in_dir, name)
        if os.path.exists(p):
            try:
                d = json.load(open(p, encoding="utf-8"))
                brief.update({k: v for k, v in d.items() if k in ("case_id", "task", "audience", "slide_count")})
            except Exception:
                pass
    for name in ("task.md", "README.md", "prompt.md"):
        p = os.path.join(in_dir, name)
        if os.path.exists(p):
            brief["task"] = open(p, encoding="utf-8", errors="ignore").read()
            break
    mats = []
    for root, _, files in os.walk(in_dir):
        if os.path.basename(root) in ("materials", "docs", "paper", "source"):
            for f in files:
                if os.path.splitext(f)[1].lower() in (".md", ".txt"):
                    mats.append(os.path.join(root, f))
    if not mats:
        for f in os.listdir(in_dir):
            if os.path.splitext(f)[1].lower() in (".md", ".txt") and f not in ("task.md",):
                mats.append(os.path.join(in_dir, f))
    brief["in_dir"] = in_dir
    brief["materials"] = mats
    text = ""
    for m in mats:
        try:
            text += "\n" + open(m, encoding="utf-8", errors="ignore").read()
        except Exception:
            pass
    brief["text"] = text
    return brief


def find_figures(in_dir):
    out = []
    for root, _, files in os.walk(in_dir):
        for f in files:
            if os.path.splitext(f)[1].lower() in (".png", ".jpg", ".jpeg", ".tif", ".tiff"):
                out.append(os.path.join(root, f))
    return sorted(out)


def fit_figure(img_path, box_w_cm, box_h_cm, out_path):
    """Scale a figure into the box without distortion, white background."""
    try:
        from PIL import Image
        im = Image.open(img_path).convert("RGB")
        iw, ih = im.size
        w_cm = min(box_w_cm, box_h_cm * iw / ih)
        h_cm = w_cm * ih / iw
        px_w = max(1, int(round(w_cm / 2.54 * 240)))
        px_h = max(1, int(round(h_cm / 2.54 * 240)))
        im = im.resize((px_w, px_h), Image.LANCZOS)
        im.save(out_path, dpi=(240, 240))
        return w_cm, h_cm
    except Exception:
        return box_w_cm, box_h_cm


def est_text_height_cm(text, width_cm, pt, bold=False):
    """Rough line-box model: CJK ~1 em wide, Latin ~0.55 em."""
    em_cm = pt * 0.03528
    cpl = max(1.0, (width_cm - 0.6) / (em_cm * (1.0 if CJK.search(text) else 0.55)))
    lines = 0
    for para in str(text).split("\n"):
        n = len(para) if CJK.search(para) else len(para) * 0.55
        lines += max(1, math.ceil(n / cpl))
    return lines * em_cm * 1.35


# --------------------------------------------------------------- deck build
def resolve_figure(fig, brief, spec_path):
    """Figures are written relative to the case, not to the current directory."""
    if not fig:
        return ""
    if os.path.isabs(fig):
        return fig if os.path.exists(fig) else ""
    for base in (brief.get("in_dir"), os.path.dirname(os.path.abspath(spec_path))):
        if base:
            cand = os.path.join(base, fig)
            if os.path.exists(cand):
                return cand
    return fig if os.path.exists(fig) else ""


def build(spec, brief, out_dir, dpi=200, spec_path=""):
    slide_count = int(spec.get("slide_count") or (spec.get("meta") or {}).get("slide_count") or 0)
    slides_spec = spec.get("slides") or []
    fig_dir = os.path.join(out_dir, "assets")
    os.makedirs(fig_dir, exist_ok=True)
    accent = (spec.get("template") or {}).get("accent", "0072B2")
    slides = []

    for i, s in enumerate(slides_spec):
        shapes, media = [], []
        kind = s.get("kind", "content")
        if kind == "title":
            shapes.append(P._sp(2, "Title", CM(1.2), CM(3.4), CM(SLIDE_W_CM - 2.4), CM(3.2),
                                P._tx_body([{"text": s.get("title", ""), "level": -1}], size=4000,
                                           bold=True, align="l", bullet=False),
                                ph='<p:ph type="ctrTitle"/>'))
            sub = s.get("subtitle", "")
            if sub:
                shapes.append(P._sp(3, "Subtitle", CM(1.2), CM(6.9), CM(SLIDE_W_CM - 2.4), CM(3.4),
                                    P._tx_body([{"text": sub, "level": -1}], size=1800,
                                               align="l", bullet=False),
                                    ph='<p:ph type="subTitle" idx="1"/>'))
            slides.append({"shapes": shapes, "notes": s.get("notes", ""), "layout": 1,
                           "media": media})
            continue

        shapes.append(P._sp(2, "Title", CM(1.0), CM(0.55), CM(SLIDE_W_CM - 2.0), CM(1.5),
                            P._tx_body([{"text": s.get("title", ""), "level": -1}], size=3000,
                                       bold=True, align="l", bullet=False),
                            ph='<p:ph type="title"/>'))

        y = 2.15
        claim = s.get("claim")
        if claim:
            shapes.append(P._sp(20, "Claim", CM(1.0), CM(y), CM(SLIDE_W_CM - 2.0), CM(1.25),
                                P._tx_body([{"text": claim, "level": -1}], size=2000,
                                           bold=True, align="l", bullet=False, color=accent)))
            y += 1.55

        fig = resolve_figure(s.get("figure"), brief, spec_path)
        s["_figure_resolved"] = fig
        has_fig = bool(fig) and os.path.exists(fig)
        body_w = 16.4 if has_fig else (SLIDE_W_CM - 2.0)
        body_h = 12.0
        bullets = s.get("bullets") or []
        paras = []
        for b in bullets:
            txt = b.get("text") if isinstance(b, dict) else str(b)
            lvl = b.get("level", 0) if isinstance(b, dict) else 0
            paras.append({"text": txt, "level": lvl})
        if paras:
            body_txt = " ".join([b.get("text", "") if isinstance(b, dict) else str(b)
                                 for b in bullets])
            need = est_text_height_cm(body_txt, body_w, int(s.get("body_pt", 1800)) / 100.0)
            body_h = max(4.6, min(12.0, need + 1.8))
        if paras:
            shapes.append(P._sp(21, "Body", CM(1.0), CM(y), CM(body_w), CM(body_h),
                                P._tx_body(paras, size=int(s.get("body_pt", 1800)), align="l"),
                                fill="F7F9FB", line="E3E8EC"))

        if has_fig:
            name = f"s{i + 1}_{os.path.splitext(os.path.basename(fig))[0]}.png"
            outp = os.path.join(fig_dir, name)
            w_cm, h_cm = fit_figure(fig, 14.0, 10.2, outp)
            x = SLIDE_W_CM - 1.0 - w_cm
            fy = y + max(0.0, (body_h - h_cm) / 2) * 0.4
            media.append((outp, f"rId{2 + len(media)}"))
            shapes.append(P._pic(30 + i, f"Figure {s.get('figure_label', '')}",
                                 media[-1][1], CM(x), CM(fy), CM(w_cm), CM(h_cm)))
            if s.get("caption"):
                shapes.append(P._sp(40, "Caption", CM(x), CM(fy + h_cm + 0.25), CM(w_cm), CM(1.2),
                                    P._tx_body([{"text": s["caption"], "level": -1}], size=1100,
                                               align="l", bullet=False, color="5A6672")))

        src = s.get("source", "")
        foot = f"{src}" if src else ""
        if foot:
            shapes.append(P._sp(41, "Source", CM(1.0), CM(17.2), CM(SLIDE_W_CM - 6.0), CM(0.9),
                                P._tx_body([{"text": "来源：" + foot, "level": -1}], size=1000,
                                           align="l", bullet=False, color="6B7785")))
        shapes.append(P._sp(42, "Page", CM(SLIDE_W_CM - 3.2), CM(17.2), CM(2.2), CM(0.9),
                            P._tx_body([{"text": str(i + 1), "level": -1}], size=1000,
                                       align="r", bullet=False, color="6B7785")))
        slides.append({"shapes": shapes, "notes": s.get("notes", ""), "layout": 2,
                       "media": media})

    pptx_path = os.path.join(out_dir, "deck.pptx")
    P.write_pptx(pptx_path, slides, title=spec.get("title", ""), author="scifig-deck",
                 theme_accent=accent)
    return pptx_path, slides, slide_count


# ------------------------------------------------------------------ render
def render_preview(pptx_path, out_dir):
    """LibreOffice is the only honest way to prove the file opens."""
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        return {}
    work = os.path.join(out_dir, "preview")
    os.makedirs(work, exist_ok=True)
    cmd = [soffice, "--headless", "--norestore", "--convert-to", "pdf",
           "--outdir", work, pptx_path]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=240)
    except Exception as exc:
        return {"error": str(exc)}
    pdf = os.path.join(work, os.path.splitext(os.path.basename(pptx_path))[0] + ".pdf")
    out = {"pdf": pdf if os.path.exists(pdf) else None, "stderr": r.stderr[-400:]}
    if out["pdf"] and shutil.which("pdftoppm"):
        subprocess.run(["pdftoppm", "-r", "110", "-png", "-f", "1", "-l", "1",
                        out["pdf"], os.path.join(work, "slide")], capture_output=True)
        pngs = sorted(f for f in os.listdir(work) if f.endswith(".png"))
        if pngs:
            out["png"] = os.path.join(work, pngs[0])
    return out


def pdf_page_count(pdf):
    try:
        import subprocess as sp
        info = sp.run(["pdfinfo", pdf], capture_output=True, text=True, timeout=30).stdout
        m = re.search(r"Pages:\s+(\d+)", info)
        return int(m.group(1)) if m else None
    except Exception:
        return None


def pdf_text(pdf):
    try:
        return subprocess.run(["pdftotext", "-layout", pdf, "-"], capture_output=True,
                              text=True, timeout=60).stdout
    except Exception:
        return ""


# ------------------------------------------------------------------ checks
def checks(spec, brief, slides_out, pptx_path, preview, target_count):
    items = []
    slides_spec = spec.get("slides") or []
    n = len(slides_spec)
    if target_count:
        items.append({"check": "deck.slide_count",
                      "status": "pass" if abs(n - target_count) <= 1 else "warn",
                      "detail": f"{n} slides against a target of {target_count}",
                      "severity": "warn"})
    missing_claim = [i + 1 for i, s in enumerate(slides_spec)
                     if s.get("kind", "content") == "content" and not s.get("claim")]
    items.append({"check": "deck.one_claim_per_slide",
                  "status": "pass" if not missing_claim else "warn",
                  "detail": ("every content slide states one claim in its subtitle"
                             if not missing_claim else
                             f"slide(s) {missing_claim} have no claim line; the audience sees a "
                             f"topic, not a statement"),
                  "severity": "warn"})

    def notes_long_enough(t):
        t = str(t or "")
        return len(CJK.findall(t)) >= 40 or len(t) >= 60
    short_notes = [i + 1 for i, s in enumerate(slides_spec)
                   if not s.get("backup") and not notes_long_enough(s.get("notes"))]
    items.append({"check": "deck.notes_present",
                  "status": "pass" if not short_notes else "warn",
                  "detail": ("every slide carries speaker notes" if not short_notes else
                             f"slide(s) {short_notes} have notes shorter than 40 Chinese characters"),
                  "severity": "warn"})

    echo = []
    for i, s in enumerate(slides_spec):
        notes = str(s.get("notes", ""))
        body = " ".join([b.get("text", "") if isinstance(b, dict) else str(b)
                         for b in (s.get("bullets") or [])])
        if not body:
            continue
        overlap = len(set(notes) & set(body)) / max(1, len(set(body)))
        if overlap > 0.85:
            echo.append(i + 1)
    items.append({"check": "deck.notes_add_value",
                  "status": "pass" if not echo else "warn",
                  "detail": ("notes add talk-track rather than repeating the bullets"
                             if not echo else
                             f"slide(s) {echo}: notes repeat the bullet text almost verbatim"),
                  "severity": "warn"})

    no_src = [i + 1 for i, s in enumerate(slides_spec)
              if s.get("kind", "content") == "content" and not s.get("source")]
    adapted = bool(spec.get("_adapted"))
    items.append({"check": "deck.source_locator",
                  "status": "pass" if not no_src else ("warn" if adapted else "fail"),
                  "detail": ("every content slide carries a source locator" if not no_src else
                             f"slide(s) {no_src} state claims without a page/figure reference"
                             + (" (starting deck carried none; add locators when adapting)"
                                if adapted else "")),
                  "severity": "warn" if adapted else "fail"})

    corpus = brief.get("text", "")
    stray = []
    for i, s in enumerate(slides_spec):
        blob = " ".join([s.get("claim", ""), s.get("caption", "")]
                        + [b.get("text", "") if isinstance(b, dict) else str(b)
                           for b in (s.get("bullets") or [])])
        for tok in NUM.findall(blob):
            if len(tok) >= 2 and tok not in corpus:
                stray.append(f"slide{i + 1}:{tok}")
    items.append({"check": "deck.numbers_traceable",
                  "status": "pass" if not stray else "fail",
                  "detail": ("every number on the slides appears in the source material"
                             if not stray else f"numbers not found in the material: {sorted(set(stray))[:8]}"),
                  "severity": "fail"})

    bad_fig = [i + 1 for i, s in enumerate(slides_spec)
               if s.get("_figure_resolved") is not None and s.get("figure")
               and not os.path.exists(s.get("_figure_resolved") or "")]
    items.append({"check": "deck.figures_resolve",
                  "status": "pass" if not bad_fig else "fail",
                  "detail": ("every referenced figure file exists" if not bad_fig else
                             f"slide(s) {bad_fig} reference figures that do not exist"),
                  "severity": "fail"})

    overflow = []
    for i, s in enumerate(slides_spec):
        if s.get("kind", "content") != "content":
            continue
        body = " ".join([b.get("text", "") if isinstance(b, dict) else str(b)
                         for b in (s.get("bullets") or [])])
        has_fig = bool(s.get("figure"))
        w = 16.4 if has_fig else (SLIDE_W_CM - 2.0)
        h = est_text_height_cm(body, w, int(s.get("body_pt", 1800)) / 100.0)
        if h > 12.0:
            overflow.append(f"slide{i + 1}≈{h:.1f}cm")
    items.append({"check": "deck.text_fits",
                  "status": "pass" if not overflow else "warn",
                  "detail": ("body text fits its box at the declared size" if not overflow else
                             f"text would overflow the body box: {overflow}; split the slide or cut words"),
                  "severity": "warn"})

    small = [i + 1 for i, s in enumerate(slides_spec)
             if int(s.get("body_pt", 1800)) < 1600]
    items.append({"check": "deck.font_floor", "status": "pass" if not small else "warn",
                  "detail": (f"body text ≥ {min([int(s.get('body_pt', 1800)) for s in slides_spec] or [1800]) / 100:.0f} pt"
                             if not small else f"slide(s) {small} use body text below 16 pt"),
                  "severity": "warn"})

    with zipfile.ZipFile(pptx_path) as z:
        names = z.namelist()
    need = ["[Content_Types].xml", "ppt/presentation.xml",
            "ppt/slideMasters/slideMaster1.xml", "ppt/slideLayouts/slideLayout1.xml",
            "ppt/theme/theme1.xml"]
    missing_parts = [p for p in need if p not in names]
    items.append({"check": "pptx.package_parts",
                  "status": "pass" if not missing_parts else "fail",
                  "detail": (f"{len(names)} parts incl. master/layout/theme"
                             if not missing_parts else f"missing parts: {missing_parts}"),
                  "severity": "fail"})
    slide_parts = [p for p in names if re.fullmatch(r"ppt/slides/slide\d+\.xml", p)]
    notes_parts = [p for p in names if re.fullmatch(r"ppt/notesSlides/notesSlide\d+\.xml", p)]
    media_parts = [p for p in names if p.startswith("ppt/media/")]
    items.append({"check": "pptx.slides_match_spec",
                  "status": "pass" if len(slide_parts) == len(slides_spec) else "fail",
                  "detail": f"{len(slide_parts)} slide parts for {len(slides_spec)} spec slides",
                  "severity": "fail"})
    items.append({"check": "pptx.notes_parts",
                  "status": "pass" if len(notes_parts) == len(slides_spec) else "warn",
                  "detail": f"{len(notes_parts)} notes parts", "severity": "warn"})

    if preview.get("pdf"):
        pages = pdf_page_count(preview["pdf"])
        items.append({"check": "deck.opens_and_renders",
                      "status": "pass" if pages == len(slides_spec) else "fail",
                      "detail": f"LibreOffice rendered {pages} page(s) from the .pptx",
                      "severity": "fail"})
        txt = pdf_text(preview["pdf"])
        titles = [str(s.get("title", "")) for s in slides_spec if s.get("title")]
        found = sum(1 for t in titles if t[:12] and t[:12] in txt)
        items.append({"check": "deck.text_recoverable",
                      "status": "pass" if titles and found >= max(1, len(titles) - 1) else "warn",
                      "detail": f"{found}/{len(titles)} slide titles readable from the rendered PDF",
                      "severity": "warn"})
    else:
        items.append({"check": "deck.opens_and_renders", "status": "warn",
                      "detail": "LibreOffice/pdftoppm unavailable: the deck could not be opened "
                                "here, only the OOXML parts were inspected", "severity": "warn"})
    _ = (slides_out, media_parts)
    return items


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--spec", default=None)
    ap.add_argument("--dpi", type=int, default=200)
    args = ap.parse_args(argv)
    os.makedirs(args.out, exist_ok=True)
    brief = load_inputs(args.input)
    spec_path = args.spec or os.path.join(args.input, "deck.json")
    if not os.path.exists(spec_path):
        tpl = {"case_id": brief["case_id"], "slide_count": 10,
               "template": {"accent": "0072B2"}, "slides": [
                   {"kind": "title", "title": "", "subtitle": "", "notes": ""},
                   {"kind": "content", "title": "", "claim": "", "bullets": [], "figure": "",
                    "caption": "", "source": "", "notes": ""}]}
        os.makedirs(os.path.join(args.out, "source"), exist_ok=True)
        json.dump(tpl, open(os.path.join(args.out, "source", "deck.template.json"), "w",
                            encoding="utf-8"), ensure_ascii=False, indent=1)
        print(json.dumps({"status": "partial", "reason": "no deck spec",
                          "template": os.path.join(args.out, "source", "deck.template.json"),
                          "materials": brief["materials"],
                          "figures": find_figures(args.input)}, ensure_ascii=False))
        return 2

    spec = json.load(open(spec_path, encoding="utf-8"))
    spec.setdefault("case_id", brief["case_id"])
    canon = os.path.join(args.out, "source", "deck.json")
    os.makedirs(os.path.dirname(canon), exist_ok=True)
    json.dump(spec, open(canon, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    pptx, slides_out, target = build(spec, brief, args.out, dpi=args.dpi, spec_path=spec_path)
    preview = render_preview(pptx, args.out)
    items = checks(spec, brief, slides_out, pptx, preview, target)
    overall = "fail" if any(i["status"] == "fail" for i in items) else (
        "warn" if any(i["status"] == "warn" for i in items) else "pass")
    os.makedirs(os.path.join(args.out, "checks"), exist_ok=True)
    json.dump({"overall": overall, "items": items},
              open(os.path.join(args.out, "checks", "checks.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)

    artifacts = {"pptx": pptx}
    if preview.get("pdf"):
        artifacts["preview_pdf"] = preview["pdf"]
    if preview.get("png"):
        artifacts["preview_png"] = preview["png"]
    status = "success" if overall != "fail" else "partial"
    limits = [f"{sum(1 for i in items if i['status'] == 'fail')} check(s) failed" ] if overall == "fail" else []
    result = {
        "case_id": spec.get("case_id"),
        "status": status,
        "artifacts": artifacts,
        "primary_result": {"slides": len(slides_out), "target_slide_count": target,
                           "overall_checks": overall},
        "export_checks": {"overall": overall, "items": items},
        "sources": [{"slide": i + 1, "source": s.get("source", "")}
                    for i, s in enumerate(spec.get("slides") or [])],
        "uncertainty": [i["detail"] for i in items if i["status"] == "warn"][:10],
        "limits": limits,
        "generated_by": {"tool": "scifig-deck", "python": sys.version.split()[0]},
    }
    json.dump(result, open(os.path.join(args.out, "result.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print(json.dumps({"status": status, "out": args.out, "slides": len(slides_out),
                      "checks": overall, "pptx": os.path.basename(pptx)}, ensure_ascii=False))
    return 0 if status == "success" else 2


if __name__ == "__main__":
    sys.exit(main())
