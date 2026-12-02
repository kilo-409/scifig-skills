# academic-template-conform — 学术 PPT 模板与格式适配

把论文内容真正套进外部模板：**母版、版式、占位符、主题字体与主题色、画布尺寸全部继承自模板**，
输出可继续编辑的 `.pptx` 与导出件，并逐项证明继承确实发生，而不是"看起来像"。

## 为什么不套默认母版

生成路径（`scifig_pptx.py`）自带母版，套模板时若沿用它，得到的是"长得很像"的另一个 deck：
母版不是单位的，改主题色整册不变，占位符也对不上。因此单独写了 `scifig_template.py`：
读模板结构 → 按字节复制模板部件 → 只新增 slide 部分，每页指向模板自带版式。

## 目录

```
SKILL.md                模板套用工作流、14 项校验、模板不合用时的处理
scripts/
  conform_deck.py       本题入口：读模板 → 组页（几何取自版式）→ 出件 → 校验 → result.json
  scifig_template.py    模板读取（画布/主题/版式/占位符几何）与"在模板上加页"的打包器
  build_deck.py         通用组页与渲染工具（文字估算、等比缩放、LibreOffice 预览）
  scifig_pptx.py        零依赖 OOXML 工具（形状、图片、备注页、slide XML）
  make_demo_template.py 生成示例单位模板（4:3、墨绿主题、Times New Roman/SimHei、三个版式）
examples/
  unit_case/            示例内容（材料 + deck.json）
  make_example_figure.py 生成示例插图，保持仓库纯文本
  example_output/       该示例的检查结果与 result.json（pptx 为运行时产物）
```

## 快速开始

```bash
python3 scripts/make_demo_template.py                       # 生成示例单位模板
python3 examples/make_example_figure.py
python3 scripts/conform_deck.py --input examples/unit_case --out /tmp/deck \
        --template scripts/unit_deck_template.pptx
```

预期：`status=success`，9 页，`checks.overall=warn`（本机缺 Times New Roman，导出件字体如实列出），
`result.json` 的 `template_applied` 显示 4:3 画布、Times New Roman/SimHei、三个版式及使用次数。

## 依赖

Python ≥3.9、Pillow；可选 LibreOffice 与 poppler 用于导出与字体核对。
无 LibreOffice 时 `exp.pages_match` 记 warn，不声称"导出已验证"。

## 打包约束

平台把本目录当作 Skill 资源上传，只接受 UTF-8 文本（≤50 个文件、单文件 500KB、合计 2MB、无软链接）。
`.pptx` 模板、示例插图与导出件都是运行时产物，不入库。
