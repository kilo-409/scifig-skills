#!/usr/bin/env python3
"""Plan a talk before drawing it: goal, audience, narrative, evidence tier, Q&A.

    python3 plan_deck.py --input /input --out /app/output --plan /input/plan.json

The deck builder already refuses to put a claim on a page without a source.  This
layer decides *which* claims exist at all, given who is listening and for how
long:

* 报告目标 -- written as something an observer could check afterwards, and tied
  to the conclusion strength the deck is allowed to claim;
* 听众 -- prior knowledge sets the share of background time; concerns and
  expected challenges become the Q&A bank;
* 叙事顺序 -- stages must run problem -> method -> result -> discussion, and a
  slide that jumps back to an earlier stage is flagged;
* 证据强度 -- a claim whose source sentence hedges ("可能", "有望") may not be
  labelled strong; the label is compared against the wording it came from;
* 问答准备 -- four categories (机制/数据/对照/局限), every answer pointing at a
  slide that exists.

Outputs the deck plus speaker script and Q&A sheet, so the talk can be given and
challenged without opening the source paper.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_deck as B          # noqa: E402
import scifig_pptx as P         # noqa: E402

STAGES = ["problem", "method", "result", "discussion"]
STAGE_CN = {"problem": "问题", "method": "方法", "result": "结果", "discussion": "讨论"}
TIERS = ["weak", "medium", "strong"]
HEDGE = ("可能", "或许", "推测", "有望", "初步", "预计", "尚需", "有待", "建议", "倾向于")
CJK = re.compile(r"[\u4e00-\u9fff]")
NUM = re.compile(r"\d+(?:\.\d+)?")
QA_CATS = ["mechanism", "data", "control", "limitation"]
QA_CN = {"mechanism": "机制", "data": "数据", "control": "对照", "limitation": "局限"}

PRIOR = {"novice": 0.30, "medium": 0.18, "expert": 0.10}   # share of talk time on background


# ------------------------------------------------------------------ planning
def derive(plan):
    """Fill in what can be computed: per-slide seconds, stage allocation, tier check."""
    c = plan.get("constraint") or {}
    minutes = float(c.get("minutes") or 15)
    slides = plan.get("slides") or []
    qa = plan.get("qa") or []
    backup = plan.get("backup") or []
    total_s = minutes * 60
    # budget: main slides take ~92% of the time, the rest is transitions and questions
    main_s = total_s * 0.92
    n = max(1, len(slides))
    default_each = main_s / n
    for sl in slides:
        if not sl.get("seconds"):
            sl["seconds"] = int(round(default_each))
    # rescale so the sum matches the budget
    tot = sum(float(s.get("seconds") or 0) for s in slides) or 1.0
    for sl in slides:
        sl["seconds"] = int(round(float(sl["seconds"]) / tot * main_s))

    prior = (plan.get("audience") or {}).get("prior", "medium")
    target_share = PRIOR.get(prior, 0.18)
    bg_s = sum(float(s.get("seconds") or 0) for s in slides
               if (s.get("stage") or "result") == "problem")
    plan["_derived"] = {
        "minutes": minutes, "total_seconds": int(total_s), "main_seconds": int(main_s),
        "background_share": round(bg_s / max(1.0, main_s), 3),
        "background_target": target_share,
        "slides": len(slides), "qa": len(qa), "backup": len(backup),
        "per_minute_slides": round(len(slides) / max(1.0, minutes), 2),
    }
    return plan


# ------------------------------------------------------------------ building
def build_with_plan(plan, brief, out_dir):
    spec = {"case_id": plan.get("case_id") or brief.get("case_id"),
            "slide_count": len(plan.get("slides") or []) + len(plan.get("backup") or []),
            "template": plan.get("template") or {"accent": "0072B2"},
            "terms": plan.get("terms") or [],
            "_adapted": False}
    slides = []
    for i, s in enumerate(plan.get("slides") or [], start=1):
        tier = (s.get("evidence") or {}).get("tier", "medium")
        slides.append({
            "kind": "title" if i == 1 and s.get("stage") == "problem" and s.get("title_slide") else "content",
            "title": s.get("title", ""),
            "claim": s.get("claim", ""),
            "bullets": [{"text": b, "level": 0} if isinstance(b, str) else b
                        for b in (s.get("bullets") or [])],
            "figure": s.get("figure", ""),
            "figure_label": s.get("figure_label", ""),
            "caption": s.get("caption", ""),
            "source": (s.get("evidence") or {}).get("source", "") + f"｜证据强度：{tier}",
            "notes": s.get("notes", ""),
        })
    if plan.get("backup"):
        slides.append({"kind": "content", "title": "备用页（不主动讲，用于问答）",
                       "claim": "以下页面只在被追问时调出", "bullets": [], "source": "备用",
                       "notes": "以下页面不进入主线时间，只在被追问时调出。", "backup": True})
        for b in plan["backup"]:
            slides.append({"kind": "content", "title": b.get("title", "备用页"),
                           "claim": b.get("claim", ""),
                           "bullets": [{"text": x, "level": 0} if isinstance(x, str) else x
                                       for x in (b.get("bullets") or [])],
                           "source": b.get("source", "备用页"), "notes": b.get("notes", ""),
                           "backup": True})
    spec["slides"] = slides
    pptx, out_slides, _ = B.build(spec, brief, out_dir, spec_path=os.path.join(out_dir, "source", "plan.json"))
    return spec, pptx, out_slides


def write_script(plan, out_dir):
    """Speaker script + Q&A sheet: what to say, how long, and what may be asked."""
    lines = [f"# {plan.get('title', '学术汇报')}：讲稿与问答单", ""]
    goal = plan.get("goal") or {}
    if goal:
        lines += ["## 报告目标", "", goal.get("statement", ""), ""]
        for c in goal.get("checkable") or []:
            lines.append(f"- 可检验：{c}")
        lines.append("")
    d = plan.get("_derived") or {}
    lines += ["## 时间预算", "",
              f"总时长 {d.get('minutes')} 分钟，主线 {d.get('slides')} 页，"
              f"平均每页 {d.get('main_seconds', 0) / max(1, d.get('slides', 1)):.0f} 秒；"
              f"背景占比 {d.get('background_share', 0) * 100:.0f}%"
              f"（目标 {(d.get('background_target') or 0) * 100:.0f}%）。", ""]
    for i, s in enumerate(plan.get("slides") or [], start=1):
        lines += [f"## 第 {i} 页 · {s.get('title', '')}（{s.get('seconds', 0)} 秒）", "",
                  f"**主张**：{s.get('claim', '')}", ""]
        ev = s.get("evidence") or {}
        lines.append(f"**证据**：{ev.get('source', '未标注')}（强度 {ev.get('tier', '?')}）")
        if ev.get("why"):
            lines.append(f"**强度理由**：{ev['why']}")
        lines.append("")
        if s.get("notes"):
            lines += [s["notes"], ""]
    qa = plan.get("qa") or []
    if qa:
        lines += ["## 问答准备", "", "| # | 类别 | 可能被问 | 口径 | 引用页 |", "|---|---|---|---|---|"]
        for j, q in enumerate(qa, start=1):
            lines.append(f"| {j} | {QA_CN.get(q.get('category'), q.get('category'))} | "
                         f"{q.get('q', '')} | {q.get('answer', '')} | 第 {q.get('ref_slide', '?')} 页 |")
        lines.append("")
    for b in plan.get("backup") or []:
        lines += [f"## 备用页 · {b.get('title', '')}", ""]
        for x in b.get("bullets") or []:
            lines.append(f"- {x if isinstance(x, str) else x.get('text', '')}")
        lines.append("")
    path = os.path.join(out_dir, "讲稿与问答单.md")
    open(path, "w", encoding="utf-8").write("\n".join(lines) + "\n")
    return path


# ------------------------------------------------------------------ checks
def plan_checks(plan, spec, brief, pptx, preview):
    items = []
    d = plan.get("_derived") or {}
    slides = plan.get("slides") or []

    tot = sum(float(s.get("seconds") or 0) for s in slides)
    want = float((plan.get("constraint") or {}).get("minutes") or 15) * 60 * 0.92
    ok_time = abs(tot - want) <= max(45.0, want * 0.12)
    items.append({"check": "plan.time_budget", "status": "pass" if ok_time else "fail",
                  "detail": (f"主线 {len(slides)} 页共 {tot / 60:.1f} 分钟，与 "
                             f"{d.get('minutes')} 分钟的报告匹配" if ok_time else
                             f"页面合计 {tot / 60:.1f} 分钟，报告时长 {d.get('minutes')} 分钟："
                             f"按当前节奏讲不完或空场"),
                  "severity": "fail"})

    prior = (plan.get("audience") or {}).get("prior", "medium")
    share = d.get("background_share", 0)
    target = PRIOR.get(prior, 0.18)
    ok_bg = abs(share - target) <= 0.12
    items.append({"check": "plan.audience_background",
                  "status": "pass" if ok_bg else "warn",
                  "detail": (f"听众先验 {prior}，背景占 {share * 100:.0f}%"
                             f"（目标 {target * 100:.0f}%）" if ok_bg else
                             f"听众先验 {prior}，背景占 {share * 100:.0f}%，目标约 "
                             f"{target * 100:.0f}%：铺垫过多会挤掉结果，过少听众跟不上"),
                  "severity": "warn"})

    order, bad_jump = [], []
    last = -1
    for i, s in enumerate(slides, start=1):
        st = s.get("stage") or "result"
        order.append(st)
        k = STAGES.index(st) if st in STAGES else -1
        if k < last:
            bad_jump.append(f"slide{i}:{st}")
        last = max(last, k)
    missing = [x for x in ("problem", "method", "result") if x not in order]
    st_ok = not bad_jump and not missing
    items.append({"check": "plan.narrative_order", "status": "pass" if st_ok else "warn",
                  "detail": ("阶段按 问题→方法→结果→讨论 推进，无回跳" if st_ok else
                             f"叙事问题：缺阶段 {missing}；回跳 {bad_jump}"), "severity": "warn"})

    no_claim = [i + 1 for i, s in enumerate(slides) if not s.get("claim")]
    items.append({"check": "plan.claim_per_slide", "status": "pass" if not no_claim else "warn",
                  "detail": ("每页一句可讲结论" if not no_claim else f"第 {no_claim} 页没有主张句"),
                  "severity": "warn"})

    corpus = brief.get("text", "")
    over, no_src, no_tier = [], [], []
    for i, s in enumerate(slides, start=1):
        ev = s.get("evidence") or {}
        if not ev.get("source"):
            no_src.append(i)
        if ev.get("tier") not in TIERS:
            no_tier.append(i)
        # a hedged sentence cannot be sold as strong evidence
        src_line = ""
        for ln in corpus.split("\n"):
            if s.get("claim") and any(tok in ln for tok in NUM.findall(s["claim"])[:2] or ["\0"]):
                src_line = ln
                break
        if ev.get("tier") == "strong" and any(h in (s.get("notes", "") + src_line) for h in HEDGE):
            over.append(i)
    items.append({"check": "plan.evidence_sourced", "status": "pass" if not no_src else "fail",
                  "detail": ("每页主张都标了源定位" if not no_src else f"第 {no_src} 页缺源定位"),
                  "severity": "fail"})
    items.append({"check": "plan.evidence_tiered", "status": "pass" if not no_tier else "warn",
                  "detail": ("每页标注证据强度" if not no_tier else f"第 {no_tier} 页未标强度"),
                  "severity": "warn"})
    items.append({"check": "plan.tier_matches_wording",
                  "status": "pass" if not over else "fail",
                  "detail": ("强度标签与原文措辞一致" if not over else
                             f"第 {over} 页把原文中带『可能/有望/推测』的结论标成 strong："
                             f"结论强度超出证据"),
                  "severity": "fail"})

    qa = plan.get("qa") or []
    cats = {q.get("category") for q in qa}
    miss_cat = [c for c in QA_CATS if c not in cats]
    items.append({"check": "plan.qa_coverage", "status": "pass" if not miss_cat else "warn",
                  "detail": (f"问答覆盖 {len(cats)} 类（机制/数据/对照/局限）" if not miss_cat else
                             f"缺少问答类别：{[QA_CN[c] for c in miss_cat]}"),
                  "severity": "warn"})
    n_main = len(slides)
    dangling = [q.get("q", "")[:18] for q in qa
                if not isinstance(q.get("ref_slide"), int) or not (1 <= q["ref_slide"] <= n_main)]
    items.append({"check": "plan.qa_points_to_slide",
                  "status": "pass" if not dangling else "fail",
                  "detail": ("每条回答都指向存在的页" if not dangling else
                             f"以下回答引用了不存在的页：{dangling}"), "severity": "fail"})
    echo = [q.get("q", "")[:14] for q in qa if q.get("answer") and q.get("q")
            and q["answer"][:20] == q["q"][:20]]
    items.append({"check": "plan.qa_answers_substantive",
                  "status": "pass" if not echo else "warn",
                  "detail": ("回答给了口径而不是复述问题" if not echo else
                             f"以下回答只是复述问题：{echo}"), "severity": "warn"})

    if plan.get("goal", {}).get("checkable"):
        items.append({"check": "plan.goal_checkable", "status": "pass",
                      "detail": f"目标写成 {len(plan['goal']['checkable'])} 条可事后检验的判据",
                      "severity": "warn"})
    else:
        items.append({"check": "plan.goal_checkable", "status": "warn",
                      "detail": "报告目标未写成可检验条目，评审无法判断汇报是否达成",
                      "severity": "warn"})

    if plan.get("backup"):
        items.append({"check": "plan.backup_slides",
                      "status": "pass" if len(plan["backup"]) >= 1 else "warn",
                      "detail": f"{len(plan['backup'])} 张备用页，放在主线之后不占讲述时间",
                      "severity": "warn"})
    return items


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--plan", default=None)
    args = ap.parse_args(argv)
    os.makedirs(args.out, exist_ok=True)
    brief = B.load_inputs(args.input)
    plan_path = args.plan or os.path.join(args.input, "plan.json")
    if not os.path.exists(plan_path):
        tpl = {"case_id": brief["case_id"], "title": "",
               "goal": {"statement": "", "checkable": []},
               "audience": {"who": "", "prior": "medium", "concerns": []},
               "constraint": {"minutes": 15, "slides": 10},
               "narrative": [], "slides": [], "qa": [], "backup": []}
        os.makedirs(os.path.join(args.out, "source"), exist_ok=True)
        p = os.path.join(args.out, "source", "plan.template.json")
        json.dump(tpl, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print(json.dumps({"status": "partial", "reason": "no plan", "template": p,
                          "materials": brief["materials"],
                          "figures": B.find_figures(args.input)}, ensure_ascii=False))
        return 2

    plan = json.load(open(plan_path, encoding="utf-8"))
    plan.setdefault("case_id", brief["case_id"])
    plan = derive(plan)
    src_plan = os.path.join(args.out, "source", "plan.json")
    os.makedirs(os.path.dirname(src_plan), exist_ok=True)
    json.dump(plan, open(src_plan, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    spec, pptx, out_slides = build_with_plan(plan, brief, args.out)
    preview = B.render_preview(pptx, args.out)
    items = plan_checks(plan, spec, brief, pptx, preview)
    items += B.checks(spec, brief, out_slides, pptx, preview, spec.get("slide_count"))
    script = write_script(plan, args.out)
    overall = "fail" if any(i["status"] == "fail" for i in items) else (
        "warn" if any(i["status"] == "warn" for i in items) else "pass")
    os.makedirs(os.path.join(args.out, "checks"), exist_ok=True)
    json.dump({"overall": overall, "items": items},
              open(os.path.join(args.out, "checks", "checks.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)

    artifacts = {"pptx": pptx, "script": script}
    for k in ("pdf", "png"):
        if preview.get(k):
            artifacts["preview_" + k] = preview[k]
    status = "success" if overall != "fail" else "partial"
    result = {
        "case_id": plan.get("case_id"), "status": status, "artifacts": artifacts,
        "primary_result": {"slides": len(out_slides), "main_slides": len(plan.get("slides") or []),
                           "backup_slides": len(plan.get("backup") or []),
                           "qa_items": len(plan.get("qa") or []),
                           "runtime_minutes": round(sum(float(s.get("seconds") or 0)
                                                        for s in plan.get("slides") or []) / 60, 1),
                           "overall_checks": overall},
        "talk_plan": plan.get("_derived"),
        "export_checks": {"overall": overall, "items": items},
        "sources": [{"slide": i + 1, "source": (s.get("evidence") or {}).get("source", "")}
                    for i, s in enumerate(plan.get("slides") or [])],
        "uncertainty": [i["detail"] for i in items if i["status"] == "warn"][:10],
        "limits": [] if status == "success" else ["one or more checks failed"],
    }
    json.dump(result, open(os.path.join(args.out, "result.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print(json.dumps({"status": status, "slides": len(out_slides),
                      "qa": len(plan.get("qa") or []), "checks": overall}, ensure_ascii=False))
    return 0 if status == "success" else 2


if __name__ == "__main__":
    sys.exit(main())
