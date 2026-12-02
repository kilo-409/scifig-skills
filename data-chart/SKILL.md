---
name: source-value-chart
description: "Turn a source table (CSV/TSV/XLSX/PDF table) into a publication-ready data chart where every bar, point and cell traces back to a specific row and column. Use when a task asks for 数据图表/柱状图/折线图/散点图/箱线图/热图/多面板图, to redraw a paper figure from its data table, to fix axis/unit/legend/label errors, or to deliver editable SVG/PDF/TIFF with journal-compliant exports. Triggers: 科研绘图, 数据图表, 重绘图表, 柱状图, 折线图, 热图, multi-panel figure, figure from data, editable chart."
---

# source-value-chart

把源表变成一张**能被读回去**的图：图上每个图元都记着它来自哪一行哪一列，
导出后再从 SVG 反读一遍，数值对不上就不算完成。

## 何时使用

- 案例给了数据表（或 PDF 里的表格），要求出柱状图/折线图/散点图/箱线图/热图/多面板图；
- 要求「重绘某篇论文的图 N」「按目标期刊样式调整」「修轴标签/单位/图例/显著性标记」；
- 要求交付可编辑矢量文件 + 合规导出件。

不适用：统计方法选择与显著性计算（只按给定结果绘制）、纯示意/机制图（用 schematic 类 Skill）。

## 运行环境

输入 `/input`（`case.json`、`task.md`、数据文件），草稿 `/app/work`，交付 `/app/output`。
依赖：Python ≥3.9、matplotlib ≥3.6、pandas ≥1.5、numpy、Pillow；可选 openpyxl（xlsx）、fontTools（CJK 字体抽取）、poppler-utils（PDF 取表与导出校验）。
缺依赖会降级并在 `limits` 写明，不静默通过。

## 工作流

### 1. 看数据，不看文件名

```bash
cd /skills/weekly-skill/scripts
python3 run_chart.py --input /input --out /app/output      # 只摄取，生成 spec 模板
```

先打开实际的数据文件（`--out /app/output` 后看 `source/chart_spec.template.json` 里预填的列名），确认：

- 哪列是分类/时间（x），哪些列是数值（y），哪些列是误差（sd/se）；
- 表头里有没有单位，例如 `concentration (μM)`；
- 是**宽表**（每个系列一列）还是**长表**（一列分组、一列数值）——长表用 `chart.pivot` 先透视；
- 有没有空值、`#N/A`、`<LOD` 这类非数值。空值会被跳过并记进 `issues`，**不许补 0、不许插值**。

若数据只在 PDF 里：

```bash
python3 pdf_tables.py --pdf /input/paper.pdf --out /app/output/data
```

它只重排 PDF 文本层里已存在的字符，并给出页码与原始行；解析不出矩形表就报错，不会猜数。

### 2. 写映射，不写数值

spec 里只出现**列名**，不出现手抄的数字（显著性标记的 y 位置除外）：

```json
{"case_id": "...", "figure_id": "fig1", "kind": "chart",
 "chart": {"type": "grouped_bar",
  "data": {"path": "data.csv"},
  "x": {"column": "genotype", "label": "Genotype"},
  "y": {"columns": ["control", "lps"], "labels": ["Control", "LPS"],
        "label": "Relative expression", "unit": "a.u."},
  "error": {"columns": {"control": "control_sd", "lps": "lps_sd"},
            "semantics": "sd", "n": 3},
  "size_mm": [89, 62], "style": "nature"}}
```

硬规则：

- `y.columns` 与 `y.labels` 必须等长；图例由 `labels` 生成，顺序与绘制顺序一致；
- 有误差列就必须声明 `semantics`（sd / sem / ci95）与 `n`，否则检查报 warn；
- 单位优先取表头括号里的量纲，`y.unit` 与之冲突会报 warn；
- 分类顺序用 `x.order` 显式固定（生物学分组别让字母序决定）；
- 长表用 `"pivot": {"index": "...", "columns": "...", "values": "..."}`；
- 多面板用 `chart.panels: [{label:"a", chart:{...}}, ...]`，每块可指向不同数据文件。

字段全表见 `references/chart_spec.md`。

### 3. 出图 + 反读校验

```bash
python3 run_chart.py --input /input --out /app/output --spec /app/output/source/chart_spec.json
```

看三样东西：

| 文件 | 看什么 |
|---|---|
| `data/svg_verify.json` | 每个图元从 SVG 反读出的数值与源值的相对误差；`marks_matched` 必须等于 `marks_total` |
| `data/marks.csv` | 一行一个图元：mark_id / 系列 / 行号 / 列名 / 源值 / 反读值 / 状态 |
| `checks/checks.json` | 图例对齐、单位、量程、误差线语义、空值、标签拼写、刻度重叠、导出合规 |

再目视一次 `figures/*.png`：标签是否被截断、图例是否压住数据、面板是否对齐。

### 4. 改图 = 改映射

```bash
python3 edit_chart.py --spec /app/output/source/chart_spec.json \
  --set 'chart.y.labels=["Control","LPS 24 h"]' --set 'chart.style="cell"' \
  --out /app/output --input /input
```

换数据用 `--data new.csv`；改尺寸用 `--size 180x80`。每次改动写入 `source/change_log.json`（before/after/revision），并重新导出全部格式、重新跑反读校验。

### 5. 交付

`result.json` 含 `case_id`、`status`、`artifacts`、`data_mapping`、`mark_table`、`svg_verify`、`export_checks`、`sources`、`uncertainty`、`change_log`、`limits`。
`output_contract` 里的字段按名填充；解析不了的留 `null` 并列入 `unmapped_contract_fields`，不编造。

## 图元—数据是怎么绑定的

1. 每个柱/点/热图单元在绘制时获得稳定 id `mark-m1_s0_p3`（面板_系列_点序），并登记源行号与列名；
2. 导出 SVG 时该 id 成为 `<g id="mark-...">`；
3. 校验器读回 SVG，取该组的几何（柱顶、点心、单元填充色），用该面板记录的坐标变换反解成数值；
4. 反解值与源值比对，相对误差 > 0.2%（热图为 1%，受色阶量化限制）判为 `mismatch`。

这条链路能抓到：轴范围/对数设置错误、柱被截断、图例与系列错位、导出时被缩放或裁剪、热图取错色阶。

## 异常处理

| 情况 | 处理 |
|---|---|
| 列名对不上（大小写/空格/全半角） | 自动归一化匹配；仍失败则报错并列出可选列名 |
| 空值 / 非数值 | 跳过该图元，记 `issues` 与 `data.missing_values`；不补零 |
| 表是长表 | 用 `chart.pivot` 透视后绘制，`data_mapping.pivot` 留痕 |
| PDF 只有图没有表 | `pdf_tables.py` 返回 0 张表并说明；不许按图猜数 |
| 中文字体缺失 | 退回 DejaVu 并在 `limits` 写明 `cjk_font_missing` |
| 分类名在材料里找不到 | `label.entity_in_materials` warn（疑似拼写错误） |
| 刻度标签重叠 | `annotations.tick_overlap` warn，建议 `x.rotate` |
| 导出失败 / 无 pdftotext | 对应检查记 `warn`，不记 `pass` |
| 图元反读不匹配 | `marks.unmatched` 报出具体 mark_id，`status=partial` |

## 交付物

```
/app/output/
├── result.json
├── figures/fig1.svg|.pdf|.png|.tif   # 可编辑源 + 导出件
├── source/chart_spec.json            # 唯一真源（映射）
├── source/marks.json                 # 图元清单与坐标
├── source/change_log.json
├── data/marks.csv                    # 图元 ↔ 源数据行/列
├── data/svg_verify.json              # 图元 → 反读数值
└── checks/checks.json
```

## 自查三问

1. 随便挑一个柱，能否在 `marks.csv` 里说出它是哪一行哪一列、值是多少、反读回来又是多少？
2. 图例每一项是否都对应一条真实绘制的系列，颜色不重复？
3. 把 `figures/fig1.svg` 拖进 Illustrator，改一个轴标题、换一次字体，是否需要重画？
