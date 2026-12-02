---
name: academic-template-conform
description: "Apply an external academic PPT template for real: read its master, layouts, placeholders, theme fonts and colours, slide size, then write the deck into those layouts with content wired into the declared placeholders. Verifies inheritance by hashing the template parts, checks margins, text overflow, the font-size ladder, per-role batch consistency and image aspect, and reports what the exported PDF actually embedded. Use for 学术 PPT 模板套用, 格式适配, 单位/会议模板, 版式约束, 批量一致性, 字体颜色, 图表适配."
---

# 学术 PPT 模板与格式适配（academic-template-conform）

模板套用最容易的失败是"看起来像"：母版没继承、占位符没接上、字号被压小硬塞、
只有前三页换了模板、导出后字体被替换。本 Skill 把每一件都变成可查的事实：

* **继承**：模板的主题、母版、版式按字节复制进输出，哈希与输入一致；
* **占位**：每页标题/正文写进该版式真实声明的占位符（`<p:ph type/idx>` 可在 slide XML 里查到）；
* **版心**：元素不出边界，正文按字号估算不溢出，溢出时给建议而不是压字号；
* **阶梯**：标题 28 / 主张 20 / 正文 18 / 图注 12 / 页脚 10 pt，逐页同角色同字号；
* **图**：按容器最紧边等比缩放，不拉伸、不超采样；
* **导出**：PDF 页数与 deck 一致，字体是否被渲染器替换如实记录。

## 何时使用

- 给了单位/会议模板（`.pptx`/`.potx`），要求把论文内容套进去并保持模板不变形；
- 需要统一整册页脚、页码、标题位置与字号层级；
- 需要说明哪些页在模板里没有对应占位符、如何替代。

不负责：研究结论的判断、图形美化、文字润色。

## 工作流

### 1. 先读模板，再动笔

```bash
python3 scripts/conform_deck.py --input /input --out /app/output --template /input/unit_template.pptx
```

没有 `deck.json` 时，先输出**模板摘要**（画布尺寸、主题字体与主题色、每个版式的占位符清单），
返回 `partial`。摘要就是"这个模板能承接什么内容"的答案，不要跳过直接套默认版式。

### 2. 写内容 spec

沿用 deck 约定：每页 `title / claim / bullets / figure / caption / source / notes`。
不要写坐标——坐标来自模板版式，写死会和模板打架。

### 3. 出件

```bash
python3 scripts/conform_deck.py --input /input --out /app/output \
        --template /input/unit_template.pptx --spec /app/output/source/deck.json
```

产物：`deck.pptx`（模板母版 + 我们的页）、`preview/deck.pdf`、`checks/checks.json`、`result.json`。
`result.json` 的 `template_applied` 记录画布尺寸、主题字体、每个版式被几页使用，`placeholder_log` 逐页记录落点。

## 校验

| 检查 | 判据 | 级别 |
|---|---|---|
| `tpl.parts_inherited` | 主题/母版/版式在输出中与模板字节一致 | fail |
| `tpl.size_match` | 画布尺寸与模板一致 | fail |
| `tpl.layout_targets` | 每页指向的版式确实来自模板 | fail |
| `tpl.placeholder_wired` | 正文真的写进 `<p:ph idx>`，不是伪装成占位符的文本框 | fail |
| `tpl.placeholder_fallback` | 版式缺正文占位符时退回文本框并记录 | warn |
| `tpl.theme_fonts` | 主题字体未被改写 | fail |
| `fmt.text_fits` | 正文与标题在版心内（估算） | warn |
| `fmt.font_ladder` | 字号阶梯单调且正文 ≥16 pt | warn |
| `fmt.batch_consistency` | 内容页标题框、页脚框逐页同位 | fail |
| `fmt.image_aspect` | 插图等比缩放 | fail |
| `fmt.image_resolution` | 源图宽度足够投影 | warn |
| `exp.pages_match` | 导出 PDF 页数 = 页数 | fail |
| `exp.fonts_reported` | 列出导出件真实字体，替换如实报告 | warn |
| `exp.text_recoverable` | 导出后标题仍可回读 | warn |

另叠加 `deck.numbers_traceable`、`deck.source_locator`、`deck.notes_add_value`。

## 模板不合用时

| 情况 | 处理 |
|---|---|
| 版式无正文占位符 | 回落文本框，`placeholder_log` 记录 `fallback`，不假装继承了占位符 |
| 模板画布过小、内容放不下 | `fmt.text_fits` 给出估算高度与可用版心，建议拆页 |
| 模板主题字体本机缺失 | 导出件字体列表里会看到替换结果，记 warn，不声称"字体正确" |
| 模板只有封面与一页版式 | 所有内容页复用该版式，`template_applied.layouts` 会显示使用次数 |
| 给了起始 deck 而非模板 | 先用 `edit_deck.py` 读回内容，再按模板重建 |

## 与其他脚本的关系

`scifig_pptx.py` 写自有母版（生成路径）；`scifig_template.py` 读外部模板并只在模板之上加页；
`conform_deck.py` 是本题入口。三者共用同一套 OOXML 工具，不依赖 python-pptx。

## 交付物

```
/app/output/
├── deck.pptx            # 模板母版/版式 + 我们的页；标题与正文是占位符
├── preview/deck.pdf
├── checks/checks.json
├── source/deck.json
├── assets/              # 等比缩放后的嵌入图
└── result.json          # template_applied + placeholder_log
```

## 自查三问

1. 在 PowerPoint 里打开"幻灯片母版"，改模板主题色，整册是否跟着变色？（不跟随 = 没继承）
2. 正文能否双击进入编辑，且光标落在版式的正文占位符里？
3. 把 deck 拷到没装模板字体的机器上导出，哪些字被替换了，能否说清？
