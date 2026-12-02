# academic-talk-planning — 学术汇报内容组织

在画任何一页之前先把汇报想清楚：**目标（可检验）、听众（先验与质疑）、叙事顺序、每页唯一主张、
证据强度、时间预算、问答库与备用页**，然后交付可放映的 `.pptx` 与可直接开讲的讲稿问答单。

判断做没做对，不看页数，看三件事：页上每个论断能否在材料里指出位置、叙事顺序是否服务于指定听众与时长、
以及从材料到成稿的取舍能否被他人复核。

## 为什么单列一层"规划"

前两题分别交付了生成（`paper-to-academic-deck`）与编辑（`academic-deck-edit`）。
本题的失败模式不在文件层面，而在取舍层面：页数与时长脱节、背景铺垫与听众不匹配、
把原文里"可能/有望"的结论讲成定论、被追问时没有口径。
这些都不是排版问题，所以做成了独立可检查的 `plan.*` 层。

## 目录

```
SKILL.md                 规划五步、plan.json 约定、12 项规划校验、与其他课题的分工
scripts/
  plan_deck.py           规划层：derive 时间预算 / 阶段分配 → 组页 → 复用 deck 引擎 → 检查 → 讲稿问答单
  build_deck.py          通用 deck 引擎（组页、渲染验证、通用检查）
  scifig_pptx.py         零依赖 OOXML 写入器（主题/母版/版式/slide/备注/媒体）
  edit_deck.py           读回既有 pptx 并按 op 编辑（备用路径）
examples/
  deck_case/             示例材料与 deck.json
  plan_case/plan.json    示例规划（15 分钟、评审组、9 主线页 + 2 备用页 + 4 条问答）
  make_example_figure.py 生成示例插图，保持仓库纯文本
  example_output/        该示例的检查结果与 result.json（pptx 由运行时生成）
```

## 快速开始

```bash
python3 examples/make_example_figure.py
python3 scripts/plan_deck.py --input examples/plan_case --out /tmp/talk --plan examples/plan_case/plan.json
```

预期：`status=success`，12 页（9 主线 + 3 备用），`checks.overall=pass`，
主线 13.8 分钟对应 15 分钟报告，输出 `讲稿与问答单.md`。

## 依赖

Python ≥3.9、matplotlib、Pillow；可选 LibreOffice 与 poppler 用于渲染验证。
无 LibreOffice 时 `deck.opens_and_renders` 记 warn，不声称"已验证可打开"。

## 打包约束

平台把本目录当作 Skill 资源上传，只接受 UTF-8 文本（≤50 个文件、单文件 500KB、合计 2MB、无软链接）。
示例插图不入库，由 `examples/make_example_figure.py` 运行时生成；`.pptx` 与预览件同样是运行时产物。
