---
name: academic-talk-planning
description: "Organise an academic talk before making slides: turn a paper into a checkable talk goal, an audience profile, a narrative order with per-slide claims and evidence tiers, a time budget, a Q&A bank and backup slides, then build the editable deck plus speaker script. Checks time budget vs minutes, background share vs audience prior knowledge, narrative stage order, evidence tier vs hedging in the source, and Q&A answers pointing at real slides. Use for 学术汇报内容组织, 组会/开题/中期/答辩/评审汇报, talk planning, 讲稿, 问答准备."
---

# 学术汇报内容组织（academic-talk-planning）

汇报不是把论文压一遍。同一份材料，组会要讲方法与进度，答辩要讲创新与边界，评审要讲结论与证据强度。
听众、时长、页数、模板、图表和问答压力共同决定"哪些内容上页、按什么顺序讲、每页留一句什么话"。

本 Skill 先做**规划**（目标、听众、叙事、证据强度、问答），再出**可放映的 deck 与讲稿**。
规划层是可检查的：每一项约束都有一条校验，而不是靠自述"已按听众调整"。

## 何时使用

- 给定论文/研究材料与一个汇报场景（谁听、多久、几页），要求组织内容并交付可讲的材料；
- 已有 deck，需要按听众与时长重排、压缩或补问答；
- 需要产出讲稿、备用页与问答口径，让讲述者不打开原文也能应付追问。

不负责：论文精读结论、图形美化、文字润色。

## 工作流

### 1. 定目标（先于任何一页）

目标必须写成**事后可检验**的判据，而不是"讲清楚本研究"：

```json
"goal": {"statement": "让评审组认可结构证据是独立的，并接受性能结论只在间歇釜条件下成立。",
         "checkable": ["评审能复述两种表征各自排除了什么",
                       "评审不再追问『是否只是吸附』"]}
```

判据决定两件事：页数与时长分配，以及结论被允许说多强（见第 4 步）。

### 2. 立听众

```json
"audience": {"who": "开题/中期评审组", "prior": "medium",
             "concerns": ["单原子是否真单分散", "去除是否来自吸附"],
             "skepticism": ["循环五次太少"]}
```

`prior` 取 `novice|medium|expert`，直接决定背景铺垫应有的时间占比（30% / 18% / 10%）。
`concerns` 与 `skepticism` 不是装饰：它们必须落到问答库里，否则就是空写。

### 3. 排叙事

`stage` 取 `problem|method|result|discussion`。要求沿此序推进、不回跳、不缺阶段——
不是按论文目录搬运章节。每页只承担一个阶段的一部分，并只留**一句主张**。

时长按分钟数自动分配（主线占 92%，其余留给转场与提问），也可逐页手写 `seconds`。

### 4. 标证据强度

```json
"evidence": {"tier": "strong|medium|weak", "source": "p1 第 4 段；图 2", "why": "有对照且给时间序列"}
```

`tier` 与原文措辞必须一致：原文写"可能/有望/推测/初步"的结论不能标成 `strong`。
这条由 `plan.tier_matches_wording` 强制——它是汇报里最容易犯又最难被自察觉的夸大。

### 5. 备问答

四类必须齐：`mechanism | data | control | limitation`。每条回答给**口径**（可直接说出口的一句话），
并用 `ref_slide` 指向一张真实存在的页；需要展开的内容放进 `backup` 备用页，不占讲述时间。

### 6. 出件

```bash
python3 scripts/plan_deck.py --input /input --out /app/output --plan /input/plan.json
```

产物：`deck.pptx`（主线页 + 备用页）、`讲稿与问答单.md`、`preview/deck.pdf`、`checks/checks.json`、`result.json`。

## 规划层校验

| 检查 | 判据 | 级别 |
|---|---|---|
| `plan.time_budget` | 各页秒数合计 ≈ 报告时长 × 92%（±12% 或 45 s） | fail |
| `plan.audience_background` | 背景页时间占比与听众先验匹配（±12 个百分点） | warn |
| `plan.narrative_order` | 阶段按 问题→方法→结果→讨论，无回跳、不缺阶段 | warn |
| `plan.claim_per_slide` | 每页一句主张 | warn |
| `plan.evidence_sourced` | 每页主张有源定位 | fail |
| `plan.evidence_tiered` | 每页标注证据强度 | warn |
| `plan.tier_matches_wording` | 带"可能/有望/推测"的原文不得标 strong | fail |
| `plan.qa_coverage` | 机制/数据/对照/局限四类齐全 | warn |
| `plan.qa_points_to_slide` | 每条回答指向存在的页 | fail |
| `plan.qa_answers_substantive` | 回答是口径，不是复述问题 | warn |
| `plan.goal_checkable` | 目标写成可事后检验的条目 | warn |
| `plan.backup_slides` | 备用页存在且排在主线之后 | warn |

另叠加通用 deck 校验：页数、来源定位、数字可溯源、引用图存在、文字不溢出、字号下限、
OOXML 部件完整、LibreOffice 能打开并渲染同样页数。

## 与其他课题的分工

| 上游 | 本 Skill | 下游 |
|---|---|---|
| 论文精读结论 | 目标/听众/叙事/强度/问答的组织与交付 | 图形美化、文字润色 |

图表来自材料或相邻绘图模块；本 Skill 只做等比嵌入、图注与编号，不重绘、不美化。

## 输入约定

`/input` 下放 `plan.json`（规划）、`materials/`（原文与图）、可选 `case.json`。
没有 `plan.json` 时输出模板与素材清单，返回 `partial`，不凭空生成内容。

## 异常处理

| 情况 | 处理 |
|---|---|
| 时长与页数矛盾 | `plan.time_budget` fail，给出实际合计分钟数 |
| 听众先验与铺垫比例不符 | warn，指出占比与目标值 |
| 叙事回跳或缺阶段 | warn，指出具体页与阶段 |
| 结论强度超过原文措辞 | fail，指出页号 |
| 问答缺类或指向不存在的页 | warn / fail |
| 缺 LibreOffice | 只做 OOXML 部件检查，记 warn，不声称已验证可打开 |

## 交付物

```
/app/output/
├── deck.pptx               # 主线页 + 备用页，母版/版式/占位符/备注页齐全
├── 讲稿与问答单.md          # 每页主张、证据与强度理由、时长、口播稿、问答表
├── preview/deck.pdf|png
├── checks/checks.json
├── source/plan.json        # 唯一真源
└── result.json
```

## 自查三问

1. 逐页念主张，念完能否复述"这页要评审记住什么"？
2. 把每页证据强度与原文那句话对一遍，有没有一条是原文犹豫而页面笃定的？
3. 合上讲稿，被问"这个数据可信吗"时，能否立刻翻到某一页？
