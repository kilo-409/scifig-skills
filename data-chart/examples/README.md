# 示例：最小调用（EXAMPLE ONLY）

演示完整链路「源表 → 映射 → 图 → 反读 → 导出」，**不是任何正式案例的答案**，也不冒充平台结果。

## 输入
```
example_case/
├── case.json              # 案例描述 + output_contract
├── spec.json              # chart_spec.json（只写列名，不写数值）
├── data.csv               # 3 基因型 × 2 条件 + SD 列
└── materials/source.md    # 一段说明文字（用于分类名拼写核对）
```

## 调用
```bash
python3 scripts/run_chart.py --input examples/example_case --out /tmp/ex \
        --spec examples/example_case/spec.json --formats svg,pdf,png,tiff
```

## 实际输出（example_output/）

> Skill 资源只接受 UTF-8 文本，故包内只保留 SVG 与 JSON/CSV；位图与 PDF 由运行时生成，
> 输出清单与实测数值见 `example_output/EXPECTED.md`。
| 文件 | 说明 |
|---|---|
| `fig1.svg` | 可编辑源：`<text>` 保留，每个柱是 `<g id="mark-...">` |
| `fig1.pdf` | 矢量导出，轴标题/图例可从文本层读回（**不随包提交**，运行时生成） |
| `fig1.png/.tif` | 600 dpi 位图（**不随包提交**，运行时生成） |
| `marks.csv` | 6 行 = 6 根柱：mark_id / 系列 / 行号 / 列名 / 源值 / 反读值 / 状态 |
| `svg_verify.json` | 反读明细与最大相对误差 |
| `result.json` | `status=success`、`marks_matched=6/6`、output_contract 已填 |

实测：`checks.overall=pass`，17 项检查全过，尺寸 89×62 mm，PNG 2102×1464 px。

## 说明什么
1. **每根柱可回查**：`marks.csv` 第 3 行 `m1_s1_p0, LPS, row 0, column lps, 1.85`。
2. **反读闭环**：同一行 `recovered=1.85`，误差 0，说明导出件里确实编码了该值。
3. **改图不重画**：
   ```bash
   python3 scripts/edit_chart.py --spec /tmp/ex/source/chart_spec.json \
           --set 'chart.y.labels=["Control","LPS 24 h"]' --out /tmp/ex --input examples/example_case
   ```
