# 示例运行的输出记录（文本版，EXAMPLE ONLY）

Skill 资源只允许 UTF-8 文本，因此这里不附带渲染出的 PDF/PNG 二进制件，而是把一次实际运行的输出逐项记录。
按下面命令重跑即得同一组文件。

```bash
python3 scripts/run_chart.py --input examples/example_case --out /tmp/ex \
        --spec examples/example_case/spec.json --formats svg,pdf,png,tiff
```

## 运行结果（2026-12-02 实测）

| 项 | 值 |
|---|---|
| status | `success` |
| checks.overall | `pass`（17 项全过） |
| 反读 | marks 6/6，最大相对误差 0.00e+00 |
| 尺寸 | 89 × 62 mm |
| PNG | 600 dpi、RGB、2102 × 1464 px |
| PDF 文本回读 | 12/12 轴标题/刻度/图例可读回 |

## 产出文件

| 文件 | 类型 | 本仓库是否附带 | 说明 |
|---|---|---|---|
| `figures/fig1.svg` | 文本 (XML) | 是（`fig1.svg`） | 每个柱为 `<g id="mark-...">`，轴与图例保留 `<text>` |
| `figures/fig1.pdf` | 二进制 | 否，运行时生成 | 矢量；字体嵌入 |
| `figures/fig1.png` | 二进制 | 否，运行时生成 | 600 dpi 原图 |
| `figures/fig1.tif` | 二进制 | 否，运行时生成 | LZW、600 dpi |
| `data/marks.csv` | 文本 | 是 | 6 行 = 6 根柱：mark_id / 系列 / 行号 / 列名 / 源值 / 反读值 / 状态 |
| `data/svg_verify.json` | 文本 | 是 | 反读明细 |
| `checks/checks.json` | 文本 | 是 | 17 项检查明细 |
| `result.json` | 文本 | 是 | 结构化结果与 output_contract |

## marks.csv 前两行（实录）

```csv
mark_id,panel,series,row,column,source_value,recovered,rel_error,status
m1_s0_p0,,Control,0,control,1.0,1.0,0.0,match
m1_s0_p1,,Control,1,control,0.72,0.72,0.0,match
```
