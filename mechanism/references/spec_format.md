# figure_spec.json 字段全表

`source/figure_spec.json` 是整张图的**唯一真源**：几何、导出件、改动记录都由它派生。
改图请改这个文件（或用 `edit.py`），不要改 SVG/PNG。

## 顶层

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `case_id` | str | 是 | 与案例一致，写入 `result.json` |
| `figure_id` | str | 否 | 输出文件名前缀，默认 `figure` |
| `kind` | str | 否 | `relationship_schematic`（默认）/ `flowchart` / `chart` |
| `title` | str | 否 | 图内标题；期刊图常省略，改放 `caption` |
| `caption` | str | 否 | 写入 SVG `<desc>` 与 `result.json` |
| `direction` | str | 否 | `LR`（左→右，默认）或 `TB`（上→下，流程图常用） |
| `canvas.width_mm` | float | 否 | 单栏 85、双栏 180（默认 180） |
| `canvas.height_mm` | float | 否 | 默认 120；`auto_height` 会收缩到内容高度 |
| `canvas.auto_expand` | bool | 否 | 内容溢出时扩画布（默认 true） |
| `style` | obj | 否 | 覆盖字号、间距、类型配色，见下 |
| `legend` | obj | 否 | `{"show":true,"position":"bottom-right"}`，或 `entries` 自定义 |
| `panels` | list | 否 | `[{"label":"a","box":[x,y,w,h]}]` 子图编号 |
| `notes` | list | 否 | 图注脚注 `[{"text":"…","evidence":{…}}]` |
| `revision` | int | 否 | 由 `edit.py` 自增 |

## entities

```json
{"id": "E2", "label": "ARF7", "type": "protein", "group": "G1",
 "shape": "roundrect", "width_mm": null, "height_mm": null,
 "pos": [40, 30], "inside": null, "bold": false,
 "evidence": {"source": "paper.pdf", "locator": "p3", "quote": "auxin activates ARF7"}}
```

| 字段 | 说明 |
|---|---|
| `id` | 唯一，SVG 中为 `node-<id>` |
| `label` | 图上文字；**不要**把解释性长句塞进来，节点会自动换行 |
| `type` | 用于配色与图例，建议：`protein` `gene` `metabolite` `cell` `process` `compartment` `stimulus` |
| `group` | 所属分区 id（画成包围框） |
| `inside` | 嵌套在另一个实体内（如膜上的通道），值为实体 id |
| `shape` | `roundrect`（默认）/ `rect` / `ellipse` / `stadium` / `diamond`（判定框） |
| `pos` | 手动定位 `[x_mm, y_mm]`，覆盖自动布局 |
| `width_mm`/`height_mm` | 固定尺寸，默认按文字自适应 |
| `max_text_mm` | 文本换行宽度上限（默认 32 mm） |
| `evidence` | 必填，见「证据」 |

## relations

```json
{"id": "R4", "from": "E5", "to": "E2", "type": "inhibit", "label": "",
 "evidence": {"source": "paper.pdf", "locator": "p3", "quote": "CTR1 represses ARF7"}}
```

- `from` 上游、`to` 下游；`type` 受控词表（见 SKILL.md 图面语法表）。
- `label` 仅在需要注明机制名（如 `phosphorylation`）时使用，默认由 `type` 决定图例文字。
- 同一对节点可有多条边，会自动分槽，不会完全重叠。

## groups

```json
{"id": "G1", "label": "Root pericycle", "fill": "#F7F9FA",
 "evidence": {"source": "paper.pdf", "locator": "p2", "quote": "within the pericycle"}}
```

分区是**包含关系**的正确画法。需要层级时用 `parent` 指向另一个 group。

## chart 模式

```json
{"kind": "chart",
 "chart": {"chart_type": "line", "data": "data.csv", "x": "time_h",
   "series": [{"column": "control", "label": "对照"},
              {"column": "treatment", "label": "处理"}],
   "error": {"mode": "sd", "columns": {"control": "sd_control"}},
   "xlabel": "时间 (h)", "ylabel": "相对表达量",
   "width_mm": 85, "height_mm": 62, "log_y": false}}
```

图表只声明**列名**，不写数值；数值来自 CSV/TSV/XLSX。图例项由 `series[].label` 生成，
与所绘列一一对应，改数据后 `edit.py --data new.csv` 重绘即同步。数据文件 sha256、行列数写入 `result.json.data_mapping`。

## 证据块（evidence）

| 字段 | 说明 |
|---|---|
| `source` | 材料文件名，须与 `/input` 中文件同名（可比对 basename） |
| `locator` | `p12` / `page 12` / `Table 2` / `Fig. 3`；页码可回查 |
| `quote` | 该处原文片段，15–40 字为宜；validator 归一化后做子串匹配 |

核验状态：`verified`（本页命中）→ `verified_other_page` → `page_only`（有定位无引文）→ `quote_not_found` → `no_source`。
前两种计入 `verified_evidence`；后三种出现在 `uncertainty` 中。

## style 覆盖

```json
{"style": {"font_pt": 7.2, "title_pt": 9.5, "legend_pt": 6.6,
           "gap_x": 17, "gap_y": 6.5, "margin": 7, "direction": "LR",
           "min_node_w": 16, "min_node_h": 9, "max_text_mm": 32,
           "edge_labels": true, "type_colors": {"protein": "#0072B2"}}}
```

字号下限 6 pt（期刊正文图常见 6–8 pt）；线宽默认 0.85 pt，不低于 0.25 pt。

## 生物机制图扩展字段（submission-mechanism）

| 字段 | 位置 | 说明 |
|---|---|---|
| `groups[].kind` | group | `box`（默认，区室方框）或 `membrane`（跨膜条带，上下头基线） |
| `groups[].height_mm` | group | 膜条带厚度，默认 5.4 mm |
| `layout` | 顶层 | `rows`（区室行布局，有膜时自动启用）或 `columns`（通用分层布局） |
| `entities[].type` | entity | `gene` / `protein` / `complex` / `receptor` / `metabolite` / `cell` / `organelle` / `process` |
| `entities[].species` | entity | 物种前缀：human→h、mouse→m、rat→r、yeast→Sc、zebrafish→z、drosophila→d |
| `entities[].aliases` | entity | 同义名列表，第一个作为规范名，其余写法自动改写 |
| `entities[].canonical` | entity | 显式指定规范名（优先于 aliases[0]） |
| `entities[].italic` | entity | 强制斜体（默认 `gene` 类型自动斜体） |
| `entities[].color` | entity | 数据编码色；一旦使用必须在 `encoding` 中声明 |
| `relations[].type` | relation | 除通用类型外支持 phosphorylate / ubiquitinate / methylate / acetylate / cleave / degrade / recruit / translocate / transcribe / translate / dimerize / secrete / stabilize |
| `relations[].feedback` | relation | 标记该边为反馈回边（回路中未标记且非虚线类型会告警） |
| `encoding[]` | 顶层 | `{"channel":"color|width|size","symbol":"#RRGGBB","meaning":"…","scale":"…"}` |

### 区室行布局（layout: rows）

按 `groups` 声明顺序自上而下排列：胞外 → 膜 → 胞质 → 核。每个区室是一条贯穿画布的横向带，
带内节点按图深度（拓扑层）从左到右排列，过宽时自动折成两段。膜带内的节点被强制居中到双层中心线。
未归组节点排在最后一行。

### 新增校验项

| 检查 | 触发条件 | 级别 |
|---|---|---|
| `layout.receptor_on_membrane` | 膜组成员偏离双层中心线 >1.8 mm | fail |
| `layout.membrane_occupancy` | 声明了膜组但无受体画在膜上 | warn |
| `layout.membrane_straddle` | 非膜蛋白压在双层上 | warn |
| `relations.glyph_collision` | 两种关系共用同一（头型, 颜色, 线型） | fail |
| `graph.feedback_loop` | 存在回路，但回边既未标 `feedback` 也非虚线类型 | warn |
| `encoding.color_coverage` | 实体显式配色未出现在 encoding 图例中 | warn |
| `encoding.color_usage` | encoding 声明的颜色未用于任何元素 | warn |
| `naming.*`（在 `source/naming.json`） | 基因写成蛋白、蛋白写成斜体、未类型化实体 | warn |
