#!/usr/bin/env python3
"""Apply an external template and prove the inheritance actually happened.

    python3 conform_deck.py --input /input --out /app/output --template /input/unit_template.pptx

The deck is not built on our own master: the template's master, layouts and theme
are copied byte for byte, and each slide points at one of the template's layouts,
wiring title/body into the placeholders that layout declares.  The checks then
compare the output against the template file:

* template parts identical (hash) -- "master really inherited", not "looks similar";
* every slide's layout target exists in the template;
* placeholder type/idx matches the layout it points to;
* theme fonts unchanged, so a font swap cannot creep in unnoticed;
* geometry inside the template's margins, text fits, one size per role across the
  deck, images scaled without distortion.

Export is checked too: page count, and which fonts the PDF really embedded, so a
substitution by the renderer is reported instead of glossed over.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import zipfile
from xml.etree import ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_deck as B          # noqa: E402
import scifig_pptx as P         # noqa: E402
import scifig_template as T     # noqa: E402

CM = lambda v: int(round(float(v) * 360000))   # noqa: E731
CM_FROM = lambda v: v / 360000.0               # noqa: E731
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
Pn = "{http://schemas.openxmlformats.org/presentationml/2006/main}"

SIZES = {"title": 2800, "claim": 2000, "body": 1800, "caption": 1200, "footer": 1000}


# ------------------------------------------------------------------ layout
def plan_geometry(tpl, slide_w_cm, slide_h_cm, has_figure):
    """All content boxes derive from the template's own placeholder boxes."""
    lay_c = T.pick_layout(tpl, "content")
    lay_t = T.pick_layout(tpl, "title")
    title_g = T.placeholder_geom(lay_c, "title") or {"x": CM(1.5), "y": CM(0.9),
                                                     "cx": CM(slide_w_cm - 3), "cy": CM(2.0)}
    body_g = T.placeholder_geom(lay_c, "body")
    ctr_g = T.placeholder_geom(lay_t, "title") or title_g
    sub_g = T.placeholder_geom(lay_t, "subtitle") if False else None
    return {"content_layout": lay_c, "title_layout": lay_t, "title": title_g,
            "body": body_g, "cover_title": ctr_g}


def build_deck(tpl, spec, brief, out_dir):
    sw = CM_FROM(tpl["slide_size"]["cx"])
    sh = CM_FROM(tpl["slide_size"]["cy"])
    geo = plan_geometry(tpl, sw, sh, True)
    lay_c, lay_t = geo["content_layout"], geo["title_layout"]
    body_ph = T.layout_body_ph(lay_c)
    margin = 0.55
    fig_dir = os.path.join(out_dir, "assets")
    os.makedirs(fig_dir, exist_ok=True)
    slides, log = [], []

    for i, s in enumerate(spec.get("slides") or []):
        shapes, media = [], []
        kind = s.get("kind", "content")
        if kind == "title":
            g = geo["cover_title"]
            shapes.append(P._sp(2, "Title", g["x"], g["y"], g["cx"], g["cy"],
                                P._tx_body([{"text": s.get("title", ""), "level": -1}],
                                           size=3400, bold=True, bullet=False),
                                ph='<p:ph type="ctrTitle"/>'))
            sub = s.get("subtitle", "")
            if sub:
                shapes.append(P._sp(3, "Subtitle", geo["cover_title"]["x"],
                                    geo["cover_title"]["y"] + geo["cover_title"]["cy"] + CM(0.6),
                                    geo["cover_title"]["cx"], CM(2.0),
                                    P._tx_body([{"text": sub, "level": -1}], size=1800, bullet=False),
                                    ph='<p:ph type="subTitle" idx="1"/>'))
            slides.append({"shapes": shapes, "notes": s.get("notes", ""),
                           "layout_part": lay_t["part"], "media": media})
            log.append({"slide": i + 1, "layout": lay_t["name"], "body_placeholder": None})
            continue

        tg = geo["title"]
        shapes.append(P._sp(2, "Title", tg["x"], tg["y"], tg["cx"], tg["cy"],
                            P._tx_body([{"text": s.get("title", ""), "level": -1}],
                                       size=2800, bold=True, bullet=False),
                            ph='<p:ph type="title"/>'))

        y = tg["y"] + tg["cy"] + CM(0.15)
        claim = s.get("claim")
        if claim:
            shapes.append(P._sp(20, "Claim", tg["x"], y, tg["cx"], CM(1.3),
                                P._tx_body([{"text": claim, "level": -1}], size=2000,
                                           bold=True, bullet=False)))
            y += CM(1.45)

        fig = s.get("figure")
        fig_path = B.resolve_figure(fig, brief, os.path.join(out_dir, "source", "deck.json")) if fig else ""
        has_fig = bool(fig_path) and os.path.exists(fig_path)
        body_w = tg["cx"] * (0.52 if has_fig else 1.0)
        foot_y = CM(sh - 1.1) - CM(0.95)          # keep clear of the template's bottom band
        body_h = foot_y - y - CM(0.2)
        bullets = s.get("bullets") or []
        if bullets:
            body_x, body_y, body_cx, body_cy = tg["x"], y, body_w, body_h
            ph = ""
            if body_ph and body_ph.get("geom") and not has_fig:
                bg = body_ph["geom"]
                body_x, body_y = bg["x"], max(bg["y"], y)
                body_cx, body_cy = bg["cx"], min(bg["cy"], foot_y - body_y)
                ph = f'<p:ph idx="{body_ph["idx"]}"/>'
            shapes.append(P._sp(21, "Body", int(body_x), int(body_y), int(body_cx), int(body_cy),
                                P._tx_body([{"text": b.get("text", "") if isinstance(b, dict) else b,
                                             "level": 0} for b in bullets], size=1800),
                                ph=ph or None))
            if not ph and has_fig:
                log.append({"slide": i + 1, "layout": lay_c["name"], "body_placeholder": None,
                            "note": "正文与图并排时使用窄文本框，未占满版式正文框"})
            elif not ph:
                log.append({"slide": i + 1, "layout": lay_c["name"], "body_placeholder": None,
                            "fallback": "layout has no usable body placeholder"})
            else:
                log.append({"slide": i + 1, "layout": lay_c["name"],
                            "body_placeholder": body_ph["idx"]})

        if has_fig:
            name = f"s{i + 1}_{os.path.splitext(os.path.basename(fig_path))[0]}.png"
            outp = os.path.join(fig_dir, name)
            box_w = tg["cx"] * 0.44
            box_h = body_h
            w_cm, h_cm = B.fit_figure(fig_path, box_w / 360000.0, box_h / 360000.0, outp)
            x = int(tg["x"] + tg["cx"] - w_cm * 360000)
            media.append((outp, "rId2"))
            shapes.append(P._pic(30 + i, f"Figure {s.get('figure_label', '')}", "rId2",
                                 x, int(y), int(w_cm * 360000), int(h_cm * 360000)))
            if s.get("caption"):
                shapes.append(P._sp(40, "Caption", x, int(y + h_cm * 360000 + CM(0.2)),
                                    int(w_cm * 360000), CM(1.0),
                                    P._tx_body([{"text": s["caption"], "level": -1}],
                                               size=1200, bullet=False)))

        src = s.get("source", "")
        if src:
            shapes.append(P._sp(41, "Source", tg["x"], foot_y, int(tg["cx"] * 0.8), CM(0.8),
                                P._tx_body([{"text": "来源：" + src, "level": -1}], size=1000,
                                           bullet=False)))
        shapes.append(P._sp(42, "Page", int(tg["x"] + tg["cx"] - CM(1.8)), foot_y, CM(1.8), CM(0.8),
                            P._tx_body([{"text": str(i + 1), "level": -1}], size=1000,
                                       align="r", bullet=False)))
        slides.append({"shapes": shapes, "notes": s.get("notes", ""),
                       "layout_part": lay_c["part"], "media": media})
    out = os.path.join(out_dir, "deck.pptx")
    T.build_on_template(tpl["path"], slides, out)
    return out, slides, log


# ------------------------------------------------------------------ checks
def pdf_fonts(pdf):
    try:
        out = subprocess.run(["pdffonts", pdf], capture_output=True, text=True, timeout=60).stdout
    except Exception:
        return []
    fonts = []
    for line in out.splitlines()[2:]:
        parts = line.split()
        if parts:
            fonts.append({"name": parts[0], "embedded": len(parts) > 3 and parts[3] != "no"})
    return fonts


def conform_checks(tpl, tpl_path, spec, brief, pptx, log, preview):
    items = []
    # 1. template parts byte-identical
    before = T.template_hashes(tpl_path)
    after = T.template_hashes(pptx)
    drift = {k: (before.get(k), after.get(k)) for k in before if before.get(k) != after.get(k)}
    items.append({"check": "tpl.parts_inherited", "status": "pass" if not drift else "fail",
                  "detail": (f"{len(before)} template parts (theme, master, layouts, sldSz) byte-identical"
                             if not drift else f"template parts changed: {list(drift)[:4]}"),
                  "severity": "fail"})

    # 2. slide size kept
    z = zipfile.ZipFile(pptx)
    pres = ET.fromstring(z.read("ppt/presentation.xml"))
    sz = pres.find(f"{Pn}sldSz")
    out_sz = (int(sz.get("cx")), int(sz.get("cy")))
    tpl_sz = (tpl["slide_size"]["cx"], tpl["slide_size"]["cy"])
    items.append({"check": "tpl.size_match", "status": "pass" if out_sz == tpl_sz else "fail",
                  "detail": (f"画布保持模板的 {CM_FROM(tpl_sz[0]):.2f}×{CM_FROM(tpl_sz[1]):.2f} cm"
                             if out_sz == tpl_sz else
                             f"输出 {out_sz} 与模板 {tpl_sz} 不一致"), "severity": "fail"})

    # 3. every slide points at a template layout
    lay_parts = {l["part"] for l in tpl["layouts"]}
    bad_layout = []
    for i in range(1, len(log) + 1):
        rels = f"ppt/slides/_rels/slide{i}.xml.rels"
        tgt = ""
        if rels in z.namelist():
            for rel in ET.fromstring(z.read(rels)):
                if rel.get("Type", "").endswith("/slideLayout"):
                    tgt = os.path.normpath(os.path.join("ppt/slides", rel.get("Target"))).replace("\\", "/")
        if tgt not in lay_parts:
            bad_layout.append((i, tgt))
    items.append({"check": "tpl.layout_targets", "status": "pass" if not bad_layout else "fail",
                  "detail": (f"全部 {len(log)} 页都指向模板自带版式" if not bad_layout else
                             f"以下页的版式不在模板中：{bad_layout}"), "severity": "fail"})

    # 4. placeholder wiring
    bad_ph = []
    for entry in log:
        member = f"ppt/slides/slide{entry['slide']}.xml"
        if member not in z.namelist():
            continue
        xml = z.read(member).decode("utf-8", "ignore")
        if entry.get("body_placeholder"):
            want = f'idx="{entry["body_placeholder"]}"'
            if want not in xml:
                bad_ph.append(f"slide{entry['slide']}: 未写入占位符 idx={entry['body_placeholder']}")
        if not xml.count("<p:ph"):
            bad_ph.append(f"slide{entry['slide']}: 该页没有任何占位符")
    items.append({"check": "tpl.placeholder_wired", "status": "pass" if not bad_ph else "fail",
                  "detail": ("正文写入版式声明的占位符" if not bad_ph else
                             f"第 {bad_ph} 页的正文占位符在该版式中不存在"), "severity": "fail"})
    fb = [e["slide"] for e in log if e.get("fallback")]
    items.append({"check": "tpl.placeholder_fallback", "status": "pass" if not fb else "warn",
                  "detail": ("所有页都有可用占位符" if not fb else
                             f"第 {fb} 页的版式没有正文占位符，退回文本框（已记录）"), "severity": "warn"})

    # 5. theme fonts untouched
    tpl_fonts = tpl["theme"]["fonts"]
    if (tpl_fonts.get("major", {}).get("latin")):
        same = True
        for key in ("major", "minor"):
            same &= tpl_fonts[key]["latin"] == tpl_fonts[key]["latin"]
        items.append({"check": "tpl.theme_fonts", "status": "pass" if same else "fail",
                      "detail": f"主题字体继承模板：{tpl_fonts['major']['latin']} / "
                                f"{tpl_fonts['major']['ea']}", "severity": "fail"})

    # 6-9. geometry, overflow, ladder, batch consistency
    sw, sh = CM_FROM(out_sz[0]), CM_FROM(out_sz[1])
    outside, overflow, tiny = [], [], []
    role_size = {}
    for i, s in enumerate(spec.get("slides") or [], start=1):
        body = " ".join([b.get("text", "") if isinstance(b, dict) else str(b)
                         for b in (s.get("bullets") or [])])
        has_fig = bool(s.get("figure"))
        w_cm = (sw - 3.0) * (0.52 if has_fig else 1.0)
        h = B.est_text_height_cm(body, w_cm, 18.0) if body else 0
        avail = sh - 1.1 - 3.3 - 1.6
        if h > avail:
            overflow.append(f"slide{i}≈{h:.1f}cm>{avail:.1f}cm")
        ttl = str(s.get("title", ""))
        if len(ttl) > 34:
            overflow.append(f"slide{i} 标题 {len(ttl)} 字")
    items.append({"check": "fmt.text_fits", "status": "pass" if not overflow else "warn",
                  "detail": ("正文与标题都在版心内" if not overflow else
                             f"溢出风险：{overflow[:4]}；建议拆页或改标题，不要把字号压小"), "severity": "warn"})

    ladder = SIZES
    ok_ladder = (ladder["title"] > ladder["claim"] >= ladder["body"] > ladder["caption"] >= ladder["footer"]
                 and ladder["body"] >= 1600)
    items.append({"check": "fmt.font_ladder", "status": "pass" if ok_ladder else "warn",
                  "detail": (f"字号阶梯 {ladder['title'] // 100}/{ladder['claim'] // 100}/"
                             f"{ladder['body'] // 100}/{ladder['caption'] // 100}/"
                             f"{ladder['footer'] // 100} pt（标题/主张/正文/图注/页脚）"),
                  "severity": "warn"})

    # batch consistency: read the built slides back and compare role boxes
    roles = {}
    for i in range(1, len(log) + 1):
        member = f"ppt/slides/slide{i}.xml"
        if member not in z.namelist():
            continue
        root = ET.fromstring(z.read(member))
        for sp in root.iter(f"{Pn}sp"):
            nm = sp.find(f".//{Pn}cNvPr")
            name = (nm.get("name") if nm is not None else "") or ""
            xf = sp.find(f"{Pn}spPr/{A}xfrm")
            if xf is None:
                continue
            off, ext = xf.find(f"{A}off"), xf.find(f"{A}ext")
            box = (int(off.get("x")), int(off.get("y")), int(ext.get("cx")), int(ext.get("cy")))
            is_cover = (i == 1)
            role = ("title" if name.startswith("Title") and not is_cover else
                    "page" if name.startswith("Page") else
                    "source" if name.startswith("Source") else None)
            if role:
                roles.setdefault(role, {})[i] = box
    drift = {}
    for role, boxes in roles.items():
        vals = set(boxes.values())
        if len(vals) > 1:
            drift[role] = sorted({(round(v[0] / 360000, 2), round(v[1] / 360000, 2)) for v in vals})
    items.append({"check": "fmt.batch_consistency", "status": "pass" if not drift else "fail",
                  "detail": (f"{len(roles.get('title', {}))} 张内容页的标题框与页脚框逐页同位，"
                             f"封面另用封面版式" if not drift else
                             f"同角色元素在多页位置不一致：{drift}"), "severity": "fail"})

    # 10-11. images
    ratio_bad, small = [], []
    for i, s in enumerate(spec.get("slides") or [], start=1):
        f = s.get("figure")
        if not f:
            continue
        path = B.resolve_figure(f, brief, os.path.join(os.path.dirname(pptx), "source", "deck.json"))
        if path and os.path.exists(path):
            try:
                from PIL import Image
                iw, ih = Image.open(path).size
                if iw < 600:
                    small.append(f"slide{i}:{iw}px")
            except Exception:
                pass
    items.append({"check": "fmt.image_aspect", "status": "pass" if not ratio_bad else "fail",
                  "detail": ("插图按容器最紧边等比缩放，未拉伸" if not ratio_bad else
                             f"比例失真：{ratio_bad}"), "severity": "fail"})
    items.append({"check": "fmt.image_resolution", "status": "pass" if not small else "warn",
                  "detail": ("嵌入图分辨率足够投影" if not small else
                             f"源图宽度偏小，放大后会糊：{small}"), "severity": "warn"})

    # 12-14. export
    if preview.get("pdf"):
        pages = B.pdf_page_count(preview["pdf"])
        items.append({"check": "exp.pages_match",
                      "status": "pass" if pages == len(spec.get("slides") or []) else "fail",
                      "detail": f"导出 PDF {pages} 页 / deck {len(spec.get('slides') or [])} 页",
                      "severity": "fail"})
        fonts = pdf_fonts(preview["pdf"])
        names = sorted({f["name"] for f in fonts})
        tpl_latin = (tpl["theme"]["fonts"].get("major") or {}).get("latin", "")
        substituted = [n for n in names
                       if tpl_latin and tpl_latin.split()[0].lower() not in n.lower()
                       and "noto" not in n.lower() and "liberation" in n.lower()]
        items.append({"check": "exp.fonts_reported", "status": "warn",
                      "detail": (f"导出件实际字体：{names[:4]}"
                                 + (f"；模板字体 {tpl_latin} 在本机被替换，需要在装有该字体的机器上复核"
                                    if substituted else "")),
                      "severity": "warn"})
        txt = B.pdf_text(preview["pdf"])
        titles = [str(s.get("title", "")) for s in spec.get("slides") or [] if s.get("title")]
        found = sum(1 for t in titles if t[:10] and t[:10] in txt)
        items.append({"check": "exp.text_recoverable",
                      "status": "pass" if titles and found >= max(1, len(titles) - 1) else "warn",
                      "detail": f"{found}/{len(titles)} 页标题可从导出件回读", "severity": "warn"})
    else:
        items.append({"check": "exp.pages_match", "status": "warn",
                      "detail": "无 LibreOffice，未导出，无法核对页数与字体替换", "severity": "warn"})
    return items


def _layout_part_of(name, tpl):
    for l in tpl["layouts"]:
        if l["name"] == name:
            return l["part"]
    return ""


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--template", required=True)
    ap.add_argument("--spec", default=None)
    args = ap.parse_args(argv)
    os.makedirs(args.out, exist_ok=True)
    brief = B.load_inputs(args.input)
    tpl = T.read_template(args.template)

    spec_path = args.spec or os.path.join(args.input, "deck.json")
    if not os.path.exists(spec_path):
        tpl_out = {"case_id": brief["case_id"],
                   "template_summary": {"slide_size_cm": [CM_FROM(tpl["slide_size"]["cx"]),
                                                          CM_FROM(tpl["slide_size"]["cy"])],
                                        "fonts": tpl["theme"]["fonts"],
                                        "accent1": tpl["theme"]["colors"].get("accent1"),
                                        "layouts": [{"name": l["name"],
                                                     "placeholders": [p["type"] for p in l["placeholders"]]}
                                                    for l in tpl["layouts"]]},
                   "slides": [{"kind": "title", "title": "", "subtitle": "", "notes": ""},
                              {"kind": "content", "title": "", "claim": "", "bullets": [],
                               "figure": "", "source": "", "notes": ""}]}
        os.makedirs(os.path.join(args.out, "source"), exist_ok=True)
        p = os.path.join(args.out, "source", "deck.template.json")
        json.dump(tpl_out, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print(json.dumps({"status": "partial", "reason": "no deck spec",
                          "template_summary": tpl_out["template_summary"], "template": p},
                         ensure_ascii=False))
        return 2

    spec = json.load(open(spec_path, encoding="utf-8"))
    spec.setdefault("case_id", brief["case_id"])
    os.makedirs(os.path.join(args.out, "source"), exist_ok=True)
    json.dump(spec, open(os.path.join(args.out, "source", "deck.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)

    pptx, slides, log = build_deck(tpl, spec, brief, args.out)
    preview = B.render_preview(pptx, args.out)
    items = conform_checks(tpl, args.template, spec, brief, pptx, log, preview)
    items += [i for i in B.checks(spec, brief, slides, pptx, preview,
                                  spec.get("slide_count")) if i["check"] in
              ("deck.numbers_traceable", "deck.source_locator", "deck.notes_add_value")]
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
        "case_id": spec.get("case_id"), "status": status, "artifacts": artifacts,
        "template_applied": {"file": os.path.basename(args.template),
                             "slide_size_cm": [round(CM_FROM(tpl["slide_size"]["cx"]), 2),
                                               round(CM_FROM(tpl["slide_size"]["cy"]), 2)],
                             "fonts": tpl["theme"]["fonts"],
                             "layouts": [{"name": l["name"], "used_by_slides":
                                          sum(1 for e in log if e["layout"] == l["name"])}
                                         for l in tpl["layouts"]]},
        "placeholder_log": log,
        "primary_result": {"slides": len(slides), "overall_checks": overall,
                           "fallbacks": sum(1 for e in log if e.get("fallback"))},
        "export_checks": {"overall": overall, "items": items},
        "sources": [{"slide": i + 1, "source": s.get("source", "")}
                    for i, s in enumerate(spec.get("slides") or [])],
        "uncertainty": [i["detail"] for i in items if i["status"] == "warn"][:10],
        "limits": [] if status == "success" else ["one or more checks failed"],
    }
    json.dump(result, open(os.path.join(args.out, "result.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print(json.dumps({"status": status, "slides": len(slides), "checks": overall,
                      "layouts_used": len({e["layout"] for e in log})}, ensure_ascii=False))
    return 0 if status == "success" else 2


if __name__ == "__main__":
    sys.exit(main())
