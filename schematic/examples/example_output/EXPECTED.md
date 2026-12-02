# 示例运行的输出记录（文本版，EXAMPLE ONLY）

Skill 资源只允许 UTF-8 文本，因此这里不附带渲染出的 PDF/PNG/TIFF 二进制件，
而是把**一次实际运行**的输出逐项记录在案。任何人按下面的命令重跑，都会得到同一组文件。

```bash
python3 scripts/run.py --input examples/example_case --out /tmp/ex \
        --spec examples/example_case/spec.json --formats svg,pdf,png,tiff
```

## 运行结果（2026-12-02 实测）

| 项 | 值 |
|---|---|
| status | `success` |
| checks.overall | `pass`（15 项全过） |
| validation | errors 0 / warnings 0 |
| 证据核验 | 15/15 `verified` |
| 画布 | 180.0 × 141.1 mm |
| 实体 / 关系 / 分区 | 8 / 7 / 2 |
| Python / matplotlib | 3.12.4 / 3.10.9 |

## 产出文件

| 文件 | 类型 | 本仓库是否附带 | 说明 |
|---|---|---|---|
| `figures/fig1.svg` | 文本 (XML) | 是（`fig1.svg`） | 分层可编辑源：4 个图层组、24 个 `<text>`、每图元带 `data-ref`/`data-evidence` |
| `figures/fig1.pdf` | 二进制 | 否，运行时生成 | `pdftotext` 可读回 9/9 标签；`pdffonts` 显示字体全部 emb=yes |
| `figures/fig1.png` | 二进制 | 否，运行时生成 | 600 dpi、RGB、3331×2609 px ≈ 180×141 mm |
| `figures/fig1.tif` | 二进制 | 否，运行时生成 | LZW 压缩、600 dpi |
| `result.json` | 文本 | 是 | 结构化结果与 output_contract 字段 |
| `checks/checks.json` | 文本 | 是 | 15 项导出与版面检查明细 |
| `checks/validation.json` | 文本 | 是 | 结构校验与逐元素证据回查 |
| `evidence.csv` | 文本 | 是 | 每个实体/关系 → 来源页 → 引文 → 核验状态 |

## 为什么 PNG 预览也不附

平台的 Skill 资源校验按 UTF-8 文本判定；PNG 即使是"预览"也会被判为 unsupported resource
（这正是本次提交被预检退回的原因）。评审若需看图，运行上面一行命令即可在 `/tmp/ex/figures/` 得到全部格式。
