# academic-deck-edit — 学术 PPT 生成与编辑

既能把论文生成学术 deck，也能**在既有 deck 上按指令编辑**：读起始 `.pptx` → 改 spec → 按母版重建，
每次改动带 before/after 与 revision，可 `--list` 比对、可 `--revert` 回退，母版与版式字节不变。

交付物是真正的 `.pptx`（母版 + 版式 + 占位符 + 备注页），不是图片拼贴；不依赖 python-pptx。

## 为什么不用 python-pptx 作为唯一路径

评测沙箱不保证装了 python-pptx，也不保证有网络。`scripts/scifig_pptx.py` 直接拼 OOXML 包：
主题、母版、封面版式、内容版式、每页 slide、notesSlide、媒体。产物经 LibreOffice 打开并渲染验证，
文字仍是占位符里的文本（可双击改字），图是嵌入媒体（可替换）。

## 目录

```
SKILL.md                      Agent 指令：主线抽取、deck.json 约定、检查表
scripts/
  build_deck.py               生成路径：读材料 → 建 deck → LibreOffice 预览 → 13 项检查 → result.json
  edit_deck.py                编辑路径：读起始 pptx → 按 op 改写 → revision 记录 / 回退 → 6 项编辑校验
  scifig_pptx.py              零依赖 OOXML 写入器（theme / master / 2 layouts / slides / notes / media）
examples/
  deck_case/                  示例输入（材料 + deck.json + 生成插图的脚本）
  make_example_figure.py      生成示例插图，保持仓库为纯文本
  example_output/             该示例的实际检查结果与 result.json（pptx 由运行时生成，不入库）
```

## 快速开始

```bash
python3 examples/make_example_figure.py
python3 scripts/build_deck.py --input examples/deck_case --out /tmp/deck --spec examples/deck_case/deck.json
```

预期：`status=success`，8 页，`checks.overall=warn` 或 `pass`，`preview/deck.pdf` 8 页。

## 依赖

Python ≥3.9、matplotlib、Pillow；可选 `soffice`（LibreOffice）与 poppler 用于渲染验证。
无 LibreOffice 时 `deck.opens_and_renders` 记 warn，只做 OOXML 部件检查，不声称"已验证可打开"。

## 边界

- 不做论文精读结论，不做研究设计判断；只负责"内容如何变成可讲、可核验、可编辑的 deck"。
- 不美化图表：图来自材料或相邻绘图模块，本模块只做等比缩放与嵌入。
- 不自动写讲稿的科学内容，只检查讲稿是否复读了 slides。
- 动画与切换效果未实现。

## 打包约束

平台把本目录当作 Skill 资源上传，只接受 UTF-8 文本。示例插图不入库，
由 `examples/make_example_figure.py` 在运行时生成；`.pptx` 与预览件同样是运行时产物。
