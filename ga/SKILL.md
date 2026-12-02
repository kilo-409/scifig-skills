---
name: graphical-abstract
description: "Design a one-page graphical abstract: fixed journal canvas, one take-home message, 3-5 panels read left to right, word budget, legibility floor, glyph preflight and byte-identical re-render; plus editable schematic/chart exports with per-element source quotes. Use for 图形摘要, graphical abstract, TOC graphic, 图文摘要, 单页摘要图. Also turns case materials (PDF/text/data tables) into a scientifically faithful, editable scientific schematic or chart, then export journal-compliant files. Use when a task asks for a 示意图/机制图/流程图/relationship schematic, to redraw or edit a published figure, to reproduce figure N from a paper, or to produce SVG/PDF/PNG/TIFF figure deliverables with traceable sources. Triggers: 科研绘图, 机制图, 示意图, 流程图, 通路图, editable figure, vector figure, figure redraw, 重绘, 改图, 导出 TIFF/EPS, 期刊格式."
---

# 图形摘要（graphical-abstract）

本 Skill 把「材料 → 实体关系 → 可编辑图稿 → 合规导出件」做成一条可重复执行的流水线。
它不追求把图做得花哨，只保证三件可被复核的事：**图上每个实体、关系和数字都能追到原文；图例/配色/坐标与数据逐项一致；交付物同时有可编辑源文件和合规导出件。**

## 何时使用

- 案例要求生成或编辑**示意图、机制图、通路图、流程图、关系图**，或按数据表重绘**图表**；
- 要求交付 SVG/PDF/PNG/TIFF/EPS，或要求「可编辑」「分层」「期刊格式」；
- 给定论文 PDF / 文字材料 / 数据表，要求复现或修正其中一张图。

不适用：统计方法与统计推断、海报版式与艺术插画、论文正文写作。

## 运行环境

输入在 `/input`（`case.json`、`task.md`、材料文件），工作目录 `/app/work`，交付到 `/app/output`。
依赖：Python 3.9+、matplotlib、numpy、pandas、Pillow；可选 fontTools（从中文字体 .ttc 抽取 SC 字面）、poppler-utils（`pdftotext`/`pdffonts`，用于导出校验）。
缺依赖时脚本会降级并**在结果里写明降级项**，不会假装通过检查。

```bash
cd /skills/weekly-skill/scripts          # 安装位置；本地开发时为 ./scripts
python3 run.py --input /input --out /app/output          # 第 1 遍：只做摄取，产出 spec 模板
```

## 图形摘要（graphical abstract）

`kind: "graphical_abstract"` 走独立的渲染与校验路径（`scripts/scifig_ga.py`），因为判据和机制图不同：
**单页、固定尺寸、一句话结论、3–5 个面板、硬性字数与字号下限、同输入必须可复现**。

```json
{"kind": "graphical_abstract", "preset": "elsevier",
 "canvas": {"width_mm": 130, "height_mm": 50},
 "title": "单原子 Cu–N4 位点驱动可见光降解抗生素",
 "message": "Cu–N4 位点把光生电子定向传给 O2，60 min 降解 98% 四环素",
 "panels": [
   {"id": "P1", "icon": "molecule", "label": "四环素污染水体", "color": "#0072B2",
    "evidence": {"source": "ga.md", "locator": "p1", "quote": "水体中抗生素残留难降解的问题"}}],
 "legend": [{"color": "#009E73", "label": "降解性能"}],
 "footnote": "可见光 (λ > 420 nm)，催化剂 0.5 g/L。"}
```

预设尺寸：`elsevier` 130×50、`acs` 89×50、`wiley` 150×60、`nature` 89×60、`cell` 85×50 mm；
给 `canvas.width_mm/height_mm` 则覆盖预设。

内置图标（`icon`）：`molecule` / `cell` / `device` / `chart` / `tissue` / `light`，均由基本图元绘制，可编辑。

**图形摘要校验**

| 检查 | 含义 | 级别 |
|---|---|---|
| `ga.canvas_matches_preset` | 画布必须等于所选期刊预设（±0.6 mm） | fail |
| `ga.panel_count` | 3–5 个面板 | warn |
| `ga.panel_labelled` | 每个面板都有一行标签，否则离开图注看不懂 | fail |
| `ga.take_home_message` | 必须有一句话结论 | warn |
| `ga.text_budget` | 总字数（中文按字计）不超过预算，默认 100 | warn |
| `ga.font_legible` | 标题/结论/标签不小于 6 pt（印刷尺寸下） | fail |
| `ga.glyphs_available` | 所有字符都能被嵌入字体绘出，否则导出成方框 | fail |
| `ga.scripts_flattened` | 上下标被展平为 ASCII，并在报告里说明改了哪些字符 | 记录 |
| `ga.encoding_legend` | 用于编码数据的颜色必须在图例里解释 | warn |
| `ga.deterministic` | 同一 spec 连续渲染两次，SVG 字节完全一致 | fail |

上下标（₂、⁻ 等）常不在中文字体里，渲染前统一展平为 `2-`、`4`，并在 `cv.meta.glyph_substitutions`
与检查项中如实记录，不静默替换。

## 工作流（严格按顺序）

### 1. 摄取材料，先读后画

```bash
python3 run.py --input /input --out /app/output
```

产出 `evidence/source_text.md`（逐页文本，带 `#p12` 定位）、`evidence/sources.json`（sha256、页数、提取方式）、`source/figure_spec.template.json`。
**必须真的读这些文件**：不要根据文件名或领域标签假设内容。若 `sources.json` 里 `note` 提示「无文本层」，说明该 PDF 是扫描件——此时不要凭印象补内容，只能依据同目录其它材料，或在 `uncertainty` 里写明限制。

### 2. 建实体—关系清单（决定对错的一步）

把材料里**确实出现**的实体抄成 `entities`，把**确实陈述**的关系抄成 `relations`，每条都带证据：

```json
{"id":"E2","label":"ARF7","type":"protein","group":"G1",
 "evidence":{"source":"paper.pdf","locator":"p3","quote":"auxin activates ARF7"}}
```

规则（违反了 validator 会报错）：

- `type` 只用受控词表：`activate` `inhibit` `sequence` `transport` `catalyze` `bind`；
  同义词会被自动映射（promote→activate、suppress/repress→inhibit、then→sequence、move→transport）。
- **包含关系不是箭头**：分区/膜/细胞器用 `groups`（或实体的 `inside`），`contains` 类型的关系会被拒绝。
- **方向即因果**：`from` 是上游（施加作用者），`to` 是下游（被作用者）。材料写「A 抑制 B」就是 `from:A, to:B, type:inhibit`。
- **只画材料里有的层级**：不要为了好看补一个「上游受体」；缺就缺。
- `locator` 写 `p3` 这类页码；`quote` 从该页原样复制一小段（15–40 字），validator 会回查。
- 标签里出现的任何**数字与单位**（浓度、时间点、倍数、温度）必须能在材料里找到；找不到就删掉，不要「大概写一个」。

字段全表见 `references/spec_format.md`。

### 3. 渲染、校验、修正

```bash
python3 run.py --input /input --out /app/output --spec /app/output/source/figure_spec.json
```

看两个文件，按报错改 spec，再跑：

- `checks/validation.json` → `errors` 必须清零；`warnings` 要么修，要么在报告里解释；
- `checks/checks.json` → `overall` 应为 `pass`（`warn` 可接受，但要在 `limits` 说明）。

同时用眼睛看 `figures/*.png`：文字是否溢出节点、箭头是否穿过别的实体、图例是否压住内容。布局引擎会尽量避让，但**人/模型复核一次**是流程的一部分。

### 4. 改图：改源文件，不重画

```bash
python3 edit.py --spec /app/output/source/figure_spec.json \
  --set "entity:E2.label=ARF7（生长素响应因子）" --out /app/output --input /input
```

支持 `--set entity:E2.label=…`、`--set relation:R4.type=inhibit`、`--remove relation:R3`、
`--add-entity '{...}'`、`--data new.csv`（图表换数据重绘）。
每次改动写入 `source/change_log.json`（before/after/revision），并重新导出全部格式——**改一个字不需要重画整张图**。

### 5. 交付

`run.py` 已写好 `/app/output/result.json`（含 `case_id`、`status`、`artifacts`、`evidence`、`data_mapping`、`export_checks`、`sources`、`uncertainty`、`change_log`、`limits`）。
若 `case.json` 声明了 `output_contract`，其字段会被逐项填充；无法按名解析的字段留 `null` 并列进 `unmapped_contract_fields`——**不要为了填满而编造**。

## 图面语法（引擎自动执行，供复核时对照）

| 关系 | 画法 | 语义 |
|---|---|---|
| activate | 实线 + 实心箭头 | 促进/激活 |
| inhibit | 实线 + 垂直短杠（⊣） | 抑制/阻断 |
| sequence | 实线 + 箭头 | 时序/流程先后 |
| transport | 虚线 + 箭头 | 转运/位移 |
| catalyze | 实线 + 箭头（绿） | 催化 |
| bind | 实线无箭头 | 结合/复合物 |
| 包含 | 嵌套容器 | 分区、膜、细胞器、panel |

布局：按拓扑层级分列（LR）或分行（TB），列内按邻居重心排序以减少交叉；连线用 A* 在候选走廊上绕开实体框；同一节点同侧的多个连线按槽位分配锚点。

## 异常处理

| 情况 | 处理 |
|---|---|
| 没有 `case.json` | 以 `/input` 目录名作为 `case_id`，继续 |
| PDF 无文本层 | 记录 `sources[].note`，只用其它材料；限制写入 `limits` |
| 缺证据 / 引文找不到 | 元素照画但标 `page_only` / `quote_not_found`，`status=partial`，列入 `uncertainty` |
| 数字在材料中不存在 | 报错并阻止 `success`；删掉或改成材料里的值 |
| 关系方向与引文矛盾 | warning（如引文写 inhibits 却画成 activate），必须复核 |
| 字体缺失 | 用 DejaVu 兜底并在 checks 里写明 `cjk_font_missing` |
| 导出失败（无 pdftotext） | 该检查记 `warn` 而非 `pass` |
| 内容超出画布 | `auto_expand` 增大画布并记录 `canvas_expanded` |
| 无法判断 | 出图 + `status=partial` + `uncertainty` 说明，**不猜** |

## 交付物清单

```
/app/output/
├── result.json                  # 结构化结果（含 output_contract 字段）
├── figures/fig.svg|.pdf|.png|.tif|.eps
├── source/figure_spec.json      # 唯一真源：实体、关系、证据、版式
├── source/scene.json            # 布局后的几何（可复现）
├── source/change_log.json       # 修订记录
├── evidence/source_text.md      # 逐页原文（复核用）
├── evidence/evidence.csv        # 每个元素的来源与核验状态
├── evidence/numbers.csv         # 图上数字的回查结果
└── checks/{validation,checks}.json
```

SVG 里每个图元有 `id`、`data-role`、`data-ref`、`data-evidence`；文字是 `<text>`（可改字、可换字体），分 `layer-containers/nodes/edges/labels` 四层。

## 自查三问

1. 图上任意一个箭头，能否在 `evidence.csv` 里找到一条被核验的原文？
2. 图例里的每一项，是否都对应图上真实出现的关系类型或实体类型？
3. 把 `figures/fig.svg` 用 Inkscape/Illustrator 打开，改一个标签、换一次字体，是否需要重画？
