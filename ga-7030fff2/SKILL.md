---
name: graphical-abstract
description: 从科研材料生成或编辑"图形摘要（Graphical Abstract）"：按期刊预设画布（Elsevier/ACS/Wiley/Nature/Cell）出图，一句话结论 + 3–5 个带编号面板 + 面板间箭头 + 图例 + 条件脚注，并做画布与预设一致、字数/字号上限、缺字（豆腐块）预检、同输入两次渲染字节一致的校验。当任务要求画 Graphical Abstract、TOC 图、图形摘要、一图概括，或要求期刊画布/字号/字形合规检查时使用。
---

# 图形摘要（Graphical Abstract，spec 驱动）

本 Skill 把"材料 → 结构化 spec → 可编辑 SVG → PDF/PNG → 合规校验 → 编辑重绘"串成可复现链路。
图由 JSON spec 驱动（**期刊预设画布 + 一句话结论 + 编号面板 + 箭头 + 图例 + 脚注**），几何由脚本确定性生成，
因此画布尺寸"声明即所得"，同一输入两次渲染字节一致。

## 何时使用 / 何时不用

- 适用：期刊图形摘要、TOC 图、一图概括结论与流程、需按期刊画布/字号/字形合规出图的场景。
- 不适用：多图多栏论文正图、统计图表数值计算、海报封面版式、艺术插画。

## 核心能力与判据对应

| 判据 | 实现 |
|-|-|
| 期刊预设画布，声明与实画一致 | 内置 `Elsevier/ACS/Wiley/Nature/Cell` 五种画布尺寸；`verify` 校验"声明的 journal 预设 == 解析出的 canvas == 渲染出的 SVG 尺寸"，不一致即报错 |
| 一句话结论 + 3–5 编号面板 + 箭头 + 图例 + 脚注 | spec 分 `conclusion/panels/arrows/legend/footnote` 五段；`verify` 校验面板数 3–5、编号 1..N、箭头端点存在、结论成句 |
| 字数与字号上限 | `rules.max_conclusion_words`、`rules.max_panel_words`、`rules.min_font_size`；超限即报 |
| 缺字预检（上下标等冷僻字形） | `missing_glyph` 用已装字体（DejaVu Sans + 自动探测的 CJK 字体）逐个字符查字形覆盖，缺字即报"tofu 风险"（上下标 ²³¹⁸₀₃ 等已确认被 DejaVu 覆盖） |
| 同输入两次渲染字节一致 | `determinism` 子命令渲染两次并比对 SHA-256，SVG 字节一致才通过 |
| 可编辑源文件与导出 | SVG 为真实 `<text>`/矢量；PDF 用 Type42 嵌入 + 自动 CJK 字体；PNG 供预览 |

## 输入输出

- 输入：`/input/case.json`、`/input/task.md`（含 `output_contract`）、材料文件本体。**读真实文件，不凭标签猜内容。**
- 中间产物（`/app/work/`）：`spec.json`、`patch.json`。
- 最终交付（`/app/output/`）：`*.svg`、`*.pdf`、`*.png`、`spec.json`、`result.json`。

## 工作流

脚本 `graphical_abstract.py` 与本 SKILL.md 同目录（安装后 `/skills/weekly-skill/graphical_abstract.py`，下称 `SCHEMATIC`）。

### Step 0 — 读任务与契约
读 `/input/task.md` 与 `/input/case.json`：记 `case_id`、`output_contract` 字段、目标期刊、材料路径。

### Step 1 — 抽取并写 spec
1. **一句话结论 → `conclusion`**：从材料提炼单句结论（≤ `max_conclusion_words`，默认 25 词），以句号结尾，长度须能放进画布。
2. **3–5 个面板 → `panels`**：每个面板 `id`+`title`（可加 `caption`），按材料的事实/流程切分；面板按顺序自动编号 1..N。
3. **面板间箭头 → `arrows`**：`from/to` 指向真实面板 `id`，方向与材料因果/时序一致。
4. **图例 → `legend.entries`**：颜色/标记与面板或材料中的分类一致，`swatch` 用面板同款配色。
5. **条件脚注 → `footnote`**：温度/压力/时间/n 值等实验条件，写入一条脚注。
6. **期刊 → `journal`**：选 `Elsevier/ACS/Wiley/Nature/Cell` 之一；不要同时写一个与预设不一致的 `canvas`（否则 `canvas_preset` 报错）。

坐标 mm、字体 pt；显式给 `x/y/w/h` 以保证精确版面与编辑不重排。

### Step 2 — 渲染
```bash
python3 SCHEMATIC render --spec spec.json --out /app/output --name figure
```
产出 `figure.svg/.pdf/.png`，并打印 `journal` 与 `canvas`。

### Step 3 — 校验（PASS 才交付）
```bash
python3 SCHEMATIC verify --spec spec.json --svg /app/output/figure.svg --pdf /app/output/figure.pdf
```
覆盖：canvas_preset、conclusion、panel_count、panel_font_size、panel_words、missing_glyph、
arrow_reference、clipping、node_overlap、roundtrip（含 SVG 尺寸 == 画布）、pdf_text。

### Step 4 — 确定性复核
```bash
python3 SCHEMATIC determinism --spec spec.json --out /app/output --name figure
```
`svg_byte_identical: true` 才通过（保证同输入两次渲染字节一致，可入版本库复核）。

### Step 5 — 编辑（任务要求时）与 result.json
编辑用 `patch.json`（`set_label/move/recolor/add/remove`）+ `SCHEMATIC edit ...`，`edit_report` 证明不丢元素、不重排。
最后写 `/app/output/result.json`：`case_id` + `output_contract` 全字段 + `status` + `sources` + `verification`（`verify`/`determinism`/`edit_report` 原样粘贴）+ `uncertainty` + `change_records`。

## spec 字段参考

```jsonc
{
  "schema_version": "3.0",
  "meta": {"title":"...", "source":"材料文件与段落", "version":1},
  "journal": "Elsevier",                 // Elsevier/ACS/Wiley/Nature/Cell
  "canvas": null,                          // 缺省用 journal 预设；显式覆盖会与预设冲突
  "conclusion": "One-sentence conclusion.",
  "rules": {"max_conclusion_words":25, "min_font_size":6, "max_panel_words":24},
  "panels": [
    {"id":"p1", "title":"Feedstock", "caption":"cheap", "x":18, "y":42, "w":28, "h":26,
     "fill":"#eef2f7", "title_font_size":7, "caption_font_size":6}
  ],
  "arrows": [ {"id":"a1", "from":"p1", "to":"p2", "label":"", "color":"#444444"} ],
  "legend": {"entries":[{"label":"catalyst A", "swatch":"#d62728"}]},
  "footnote": "Conditions: 25 °C, 1 atm, 24 h; isolated yields (n=3).",
  "labels": []
}
```

- 期刊预设画布（mm）：Elsevier 132×88、ACS 86×46、Wiley 120×40、Nature 89×89、Cell 220×110。
- 面板 `title_font_size`/`caption_font_size` 缺省 7pt/6pt，均不得低于 `min_font_size`（默认 6pt）。
- `conclusion` 单句、≤ 25 词、句号结尾，且宽度不得超出画布（否则报"will clip"）。

## 常见失败与修复

- **画布与预设不符**：`[canvas_preset]` → 删掉多余的 `canvas` 覆盖，或把 `journal` 改成匹配的期刊。
- **字号过小**：`[panel_font_size]` → 把标题/脚注字号提到 ≥ `min_font_size`，或确有需要时调低 `rules.min_font_size`。
- **缺字豆腐块**：`[missing_glyph]` → 换用字体覆盖的字形（如用 `±`/`µ`/`→`/希腊字母，避免生僻 emoji/冷僻汉字扩展区），或改用 `superscript/subscript` 已覆盖的 Unicode 上下标。
- **结论过长/超词**：`[conclusion]` → 缩短到 ≤ 25 词并保证单行宽度可容纳。
- **面板数不对**：`[panel_count]` → 保持在 3–5 个，编号自动 1..N。
- **箭头悬空**：`[arrow_reference]` → `from/to` 指向存在的面板 `id`。

## 异常处理与 limits

- 材料缺失/无法判断：`status=partial` + `uncertainty`，不编造结论/条件/分类。
- 结论与材料矛盾：以材料正文为准，矛盾写入 `uncertainty`。
- 字体缺失/导出失败：读报错，降级为纯 SVG，`uncertainty` 注明。
- **不做**：面板内部科学插画/图像的自动绘制（面板只承载编号 + 标题 + 短说明，正文图像需另行提供）；不做统计图表数值计算。

## 最小调用示例

见 `examples/ga_spec.json`（Elsevier 四面板催化级联，**仅示意接口，不冒充正式案例答案**）。运行：

```bash
python3 SCHEMATIC render --spec examples/ga_spec.json --out /app/work/example --name example
python3 SCHEMATIC verify --spec examples/ga_spec.json --svg /app/work/example/example.svg --pdf /app/work/example/example.pdf
python3 SCHEMATIC determinism --spec examples/ga_spec.json --out /app/work/example --name example
```

## 边界与限制

- 面板自动布局仅在缺 `x/y` 时水平均分；复杂版面建议显式坐标。
- 文字宽度用字形启发式估计（CJK≈1.0 em、ASCII≈0.62 em）；缺字判定以已装字体实际字形表为准。
- PDF 的 CJK 依赖运行时 CJK 字体（自动探测）；无 CJK 字体时 SVG 仍正确、PDF 文字缺失并如实报出。
