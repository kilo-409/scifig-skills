# 示例：最小调用（EXAMPLE ONLY）

本目录演示一次完整的「材料 → 图稿 → 导出 → 证据」，用于说明接口，**不是任何正式案例的答案**，也不冒充平台测试结果。

## 输入

```
example_case/
├── case.json                     # 案例描述 + output_contract 字段
├── spec.json                     # figure_spec.json（实体、关系、证据、版式）
└── materials/lac_operon.md       # 示例材料：乳糖操纵子的教科书级要点
```

`materials/lac_operon.md` 是公开教科书知识的一段浓缩文字，仅 6 句，长度接近真实案例中的“方法段/图注段”，用来演示：
激活（CAP–cAMP → lacZYA）、抑制（LacI ⊣ lacZYA）、抑制的解除（Allolactose ⊣ LacI）、转运（LacY 摄取乳糖）、催化（LacZ 转化乳糖）、以及分区包含（Extracellular / Cytoplasm）。

## 调用

```bash
python3 scripts/run.py --input examples/example_case --out /tmp/example_out \
        --spec examples/example_case/spec.json --formats svg,pdf,png,tiff
```

## 本次实际输出（example_output/）

> Skill 资源只接受 UTF-8 文本，故包内只保留 SVG（文本）与各类 JSON/CSV 记录；PDF/PNG/TIFF 由运行时生成，
> 其尺寸、dpi、检查结果逐项记录在 `example_output/EXPECTED.md`。

| 文件 | 说明 |
|---|---|
| `fig1.svg` | 分层可编辑源文件：`layer-containers/nodes/edges/labels`，文字为 `<text>`，每个图元带 `data-ref`/`data-evidence` |
| `fig1.pdf` | 矢量导出；`pdftotext` 可读回全部 9 个标签（**不随包提交**，运行时生成） |
| `fig1.png/.tif` | 600 dpi 位图（**不随包提交**，运行时生成） |
| `result.json` | 结构化结果：`status=success`、15/15 证据核验、output_contract 已逐项填充 |
| `checks/` | 导出合规与校验明细 |
| `evidence.csv` | 每个实体/关系 → 来源页 → 引文 → 核验状态 |

实测：`validation.errors=[]`，`checks.overall=pass`，画布 180×141 mm（自动分带以维持双栏宽度），PNG 600 dpi、RGB、像素与 mm 一致。

## 这次示例能说明什么

1. **箭头不是装饰**：6 条边分别落在 transport / activate / catalyze / inhibit / sequence 五类，画法各不相同；包含关系用分区框，不用箭头。
2. **证据可回查**：每条 `quote` 都能在 `materials/lac_operon.md` 中按页找到，`evidence.csv` 逐条给出 `verified`。
3. **可编辑**：改一个标签不需要重画——
   ```bash
   python3 scripts/edit.py --spec /tmp/example_out/source/figure_spec.json \
           --set "entity:E5.label=LacI（阻遏蛋白）" --out /tmp/example_out \
           --input examples/example_case
   ```
   会重导全格式并把 before/after 写进 `source/change_log.json`。

## 已知不足

8 个实体、7 个层级列超出 180 mm 双栏宽度，引擎自动折成两带（4+3）以守住宽度，代价是第二带的读序不如单带顺。真实案例若层级更多，建议在 spec 中用 `pos` 手动指定 2–3 个关键实体位置，或把 `canvas.width_mm` 提到 190。
