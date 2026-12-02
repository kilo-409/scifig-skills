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
