# 运行验证记录（实际执行，非声明）

本文件记录 **2026-12-02 在本机实际运行** 的结果，供评审复核。所有数字取自对应目录下的 `result.json` / `checks/*.json`，未做修饰。
平台侧（Harbor / DeepSeek Harness）在 3 个固定案例上的运行结果由平台生成，本文不涉及、也不预测。

## 环境

| 项 | 值 |
|---|---|
| Python | 3.12.4 |
| matplotlib | 3.10.9 |
| pandas / numpy | 2.3.1 / 2.3.2 |
| Pillow | 12.2.0 |
| fontTools | 4.62.1 |
| poppler | 24.02.0（pdftotext / pdffonts / pdfinfo / pdftoppm） |
| 字体 | Noto Sans CJK SC（从 `/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc` 抽取 SC 字面）、DejaVu Sans |

## 运行 1 — 关系示意图（示例案例，8 实体 / 7 关系 / 2 分区）

```
run.py --input examples/example_case --out /tmp/ex_out --spec .../spec.json --formats svg,pdf,png,tiff
```

| 指标 | 结果 |
|---|---|
| status | `success` |
| validation.errors / warnings | 0 / 0 |
| 证据核验 | 15/15 `verified`（5 类关系 + 2 个分区 + 8 个实体） |
| checks.overall | `pass`（15 项全通过） |
| 画布 | 180.0 × 141.1 mm（双栏宽，自动分带） |
| PDF 文字回读 | 9/9 标签可由 `pdftotext` 读回 |
| PDF 字体 | 2 个字体全部 `emb=yes` |
| PNG | 600 dpi、RGB、`3331×2609` px ≈ 141 mm |
| SVG | 24 个 `<text>`、0 空文本、4 个图层组、实体/关系 id 齐全 |

## 运行 2 — 数据驱动图表（2 序列 + 误差棒）

```
run.py --input /tmp/d2 --out /tmp/d2/out --spec /tmp/d2/spec.json
```

| 指标 | 结果 |
|---|---|
| status / checks | `success` / `pass` |
| 画布 | 85.0 × 62.0 mm（单栏） |
| 图例 | 2 项，由 `series[].label` 生成，与所绘列一一对应 |
| 数据映射 | CSV sha256 + 5 行 × 5 列写入 `data_mapping` |
| 中英文混排 | 轴标题「时间 (h)」「相对表达量」正常嵌入并可回读 |

## 运行 3 — 源文件编辑（改标签 → 重导全格式）

```
edit.py --spec .../source/figure_spec.json --set "entity:E5.label=LacI（阻遏蛋白）"
```

| 指标 | 结果 |
|---|---|
| revision | 1 → 2 |
| change_log | `before="LacI" / after="LacI（阻遏蛋白）"` |
| 重导 | SVG / PDF / PNG / TIFF 全部重新生成（`run_config.json` 记住格式集合） |
| 节点自适应 | 标签变长后节点自动加宽换行，未溢出 |

## 运行 4 — 异常拦截（故意做错，验证报错能力）

对示例 spec 注入三处错误：删除 E2 证据、把 E3 标签改成 `LacZ (25 mM induced)`、把 CAP–cAMP 那条边改成 `inhibit`（引文写的是「激活转录」）。

| 注入的错误 | 系统响应 | 是否按预期 |
|---|---|---|
| 缺证据 | error：`entity E2: evidence missing (no evidence block)` | 是 |
| 编造浓度 | error：`entity E3: number '25 mM' not found in materials` | 是 |
| 极性矛盾 | warning：`relation R6: drawn as inhibition but quote mentions activation` | 是 |
| 最终状态 | `status=partial`，图仍产出，问题写入 `uncertainty`/`limits` | 是 |

> 说明：第一次跑该测试时「编造浓度」未被拦下，原因是输出目录位于输入目录内、被再次摄取，语料污染了自己生成的 `numbers.csv`。已修复为显式排除输出目录与自身产物，复测通过。这条修正是用真实失败换来的，保留在记录里。

## 运行 5 — 无 spec 的首遍（只摄取）

| 指标 | 结果 |
|---|---|
| status | `partial`，`reason="figure spec not supplied"` |
| 产出 | `evidence/source_text.md`、`sources.json`、`source/figure_spec.template.json` |
| 说明 | 不产出任何图，也不编造图；`limits` 写明「未渲染」 |

## 未覆盖 / 已知限制

1. **平台 3 个固定案例未在本地运行**：案例材料不在本地，无法预跑；本文不声称任何平台分数。
2. **扫描版 PDF（无文本层）**：仅记录 `sources[].note="no text layer"` 并降级，未做 OCR；此类案例的证据核验会大量落在 `quote_not_found`。
3. **强循环 / > 40 实体**：分层布局会拥挤，需用 `pos` 手动定位；未做力导向或全局优化。
4. **EPS 导出**：代码路径存在（matplotlib eps），本次未纳入回归。
5. **中文引文匹配**：做了 NFKC、全半角、空白归一化；PDF 断行导致的引文跨行仍可能漏配（记为 `quote_not_found`，不视为通过）。
6. **`cjk_font_missing`**：目标机若无中文字体，中文会退化为兜底字形并在 `limits` 写明；未内置字体文件（避开二进制与授权问题）。

## 复核方式

```bash
# 与本文一致的复现（示例案例）
python3 scripts/run.py --input examples/example_case --out /tmp/recheck \
        --spec examples/example_case/spec.json --formats svg,pdf,png,tiff
python3 - <<'PY'
import json; r=json.load(open('/tmp/recheck/result.json'))
print(r['status'], r['export_checks']['overall'], len(r['uncertainty']))
PY
```

预期：`success pass 0`。
