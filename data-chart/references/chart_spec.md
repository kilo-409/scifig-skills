# chart_spec.json 字段全表

`source/chart_spec.json` 是唯一真源：图元、导出件、改动记录都由它派生。改图请改此文件（或用 `edit_chart.py`）。

## 顶层

| 字段 | 类型 | 说明 |
|---|---|---|
| `case_id` | str | 写入 `result.json` |
| `figure_id` | str | 输出文件名前缀，默认 `figure` |
| `kind` | str | 固定 `chart` |
| `title` | str | 可选；期刊图通常不放标题 |
| `chart` | obj | 单图或面板容器，见下 |
| `revision` | int | 由 `edit_chart.py` 自增 |

## chart（单图）

| 字段 | 类型 | 说明 |
|---|---|---|
| `type` | str | `bar` / `grouped_bar` / `stacked_bar` / `line` / `scatter` / `box` / `heatmap` |
| `data.path` | str | 相对 `/input` 的表路径（csv/tsv/xlsx/json） |
| `data.sheet` | str/int | xlsx 工作表 |
| `pivot` | obj | 长表透视：`{"index","columns","values","aggfunc"}` |
| `x.column` | str | 分类/时间列；热图时为行标签列 |
| `x.label` | str | 轴标题；缺省用列名 |
| `x.order` | list | 显式分类顺序（缺省为数据出现顺序） |
| `x.rotate` | num | 刻度旋转角度（长标签用 30–45） |
| `y.columns` | list | 数值列（宽表：每系列一列） |
| `y.labels` | list | 图例文字，须与 `y.columns` 等长 |
| `y.label` | str | y 轴标题（不含单位） |
| `y.unit` | str | 单位；缺省从列名括号中提取 |
| `error.columns` | obj | `{数值列: 误差列}` |
| `error.semantics` | str | `sd` / `sem` / `ci95` / `range` |
| `error.n` | int | 每组样本量 |
| `significance` | list | `[{"x1":"WT","x2":"KO","y":2.1,"text":"**"}]` |
| `legend.show` / `position` / `ncol` | | `position` 取 matplotlib 的 loc 名，如 `upper right` |
| `log.x` / `log.y` | bool | 对数轴（值必须为正，否则检查报 fail） |
| `cmap` / `vmin` / `vmax` / `colorbar` / `colorbar_label` | | 热图专用 |
| `style` | str | `default` / `nature` / `cell` / `slides` |
| `style_overrides` | obj | 覆盖 `font_pt`、`line_pt`、`tick_len`、`width_mm` 等 |
| `size_mm` | [w,h] | 图面尺寸；单栏 85–89、双栏 180 |

## chart.panels（多面板）

```json
{"grid": [2,2],
 "panels": [
   {"label": "a", "chart": {"type": "bar", "data": {"path": "a.csv"}, "x": {...}, "y": {...}}},
   {"label": "b", "chart": {"type": "line", "data": {"path": "b.csv"}, ...}}
 ]}
```

- 面板可各自指向不同数据文件；未指定时继承顶层 `chart` 的 `data`；
- 面板字母按 `label` 画在左上角；
- 面板几何由 `grid` 与面板数决定，四个面板以上自动 2×N。

## 样式预设

| style | 字号 | 线宽 | 默认尺寸 | 场景 |
|---|---|---|---|---|
| `default` | 7.5 | 0.9 | 89×66 | 通用 |
| `nature` | 7.0 | 0.75 | 89×60 | 单栏投稿 |
| `cell` | 7.0 | 0.8 | 85×60 | 单栏投稿 |
| `slides` | 9.0 | 1.2 | 160×100 | 汇报 |

配色固定为 Okabe-Ito 顺序（色盲友好）：`#0072B2 #E69F00 #009E73 #D55E00 #CC79A7 #56B4E9 #8C6D31 #7F7F7F`。

## 图元 id 规则

`mark-m{面板}_{s系列}_p{点序}`（柱/线/散点）、`mark-m{面板}_r{行}_c{列}`（热图）、`mark-m{面板}_s{系列}`（箱线图）。
SVG 中对应 `<g id="mark-...">`；`data/marks.csv` 逐行给出其源行列与反读值。
