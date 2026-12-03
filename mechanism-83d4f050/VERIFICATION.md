# 验证记录（生物机制图/通路图 · 正例 + 反例实测）

本文件记录 `mechanism.py` 各能力的**实际运行结果**。每条检查配正例（应通过）与反例（故意做错，应报错），
反例证明"抑制与激活画反 / 基因未斜体 / 反馈极性未标注 / 别名冲突"会被检查抓到。

## 运行环境

- Python 3.12.4，numpy，matplotlib（`pdf.fonttype=42`，自动注册 Noto/Droid CJK 字体）
- `pdftotext`（poppler）；脚本 `submission-mechanism/mechanism.py`；示例 `examples/mechanism_spec.json`

## 1. 正例：EGFR-MAPK-STAT 通路 + 负反馈

spec：4 个分区（膜外/膜/细胞质/细胞核）、6 个实体（物种前缀 Hs、基因 MYC 斜体、蛋白正体、EGFR 别名
ERBB1/HER1）、6 条关系（binding/activation/phosphorylation/translocation/activation/inhibition+负极性）、
自动图例。

```bash
python3 mechanism.py render    --spec examples/mechanism_spec.json --out out/
python3 mechanism.py verify    --spec examples/mechanism_spec.json --svg out/mechanism_spec.svg --pdf out/mechanism_spec.pdf
python3 mechanism.py roundtrip --spec examples/mechanism_spec.json --svg out/mechanism_spec.svg
```

实测：

- `verify` → `status: PASS`，`n_issues: 0`（10 项检查 + roundtrip + pdf_text 全过）。
- `roundtrip` → `ok: true`，entities 6/6，relations 6/6；斜体与关系画法均与 spec 一致。
- `pdf_text` → `ok: true`，`n_chars: 719`（pdftotext 抽到全部实体符号与分区标签）。
- 关系画法可区分：binds ●、activates →、phosphorylates →P、translocates →虚线、inhibition →⊥ 且带 "−"。

## 2. 反例：抑制与激活画反被抓到

关系 `r5` 声明 `kind=activation` 但 `label="inhibits transcription"`：

实测 `verify` → `status: FAIL`，退出码 1：

```
[relation_semantics] relation 'r5' kind=activation but label 'inhibits transcription' says inhibition (drawn reversed)
```

## 3. 反例：基因未斜体被抓到

实体 `myc`（`type=gene`）加 `italic:false` 覆盖：

实测 `verify` → `status: FAIL`，退出码 1：

```
[gene_italic] entity 'myc' is type=gene but not italic (gene symbols must be italic)
```

## 4. 反例：反馈极性未标注被抓到

负反馈边 `r6`（mapk→egfr inhibition）删除 `polarity`，使 egfr↔mapk 环无极性：

实测 `verify` → `status: FAIL`，退出码 1：

```
[feedback_polarity] feedback loop egfr -> mapk lacks polarity (no relation carries 'positive'/'negative')
```

## 5. 反例：别名冲突被抓到（加分项）

两个实体 `egfr`、`mapk` 同时声明别名 `ERBB1`：

实测 `verify` → `status: FAIL`，退出码 1：

```
[alias_unification] alias 'ERBB1' used by multiple entities: egfr, mapk (must map to one canonical symbol)
```

## 6. 正例：编辑不丢元素、不重排

补丁：`myc` 改名 `c-MYC`、`mapk` 上移 8 mm、`egfr` 换色：

实测 `edit_report`（元素 12 → 12，6 实体 + 6 关系）：

```
ok: true
lost_elements: []
changed_untouched: []       # 未点名元素逐字节不变 = 不重排
changed_touched: [entity:egfr, entity:mapk, relation:r2, relation:r3, relation:r6]
```

（`mapk` 移动后，与其相连的 r2/r3/r6 三条关系自动重新锚定，其余元素不变。）

## 结论

- 判据"实体—关系可区分画法/图例自解释、基因斜体蛋白正体、物种前缀+别名统一、膜结构与分区、反馈环可读"
  均有正例实测通过；
- 验收要求的三个反例（抑制与激活画反 §2、基因未斜体 §3、反馈极性未标注 §4）均实测 `status: FAIL` 且退出码 1，
  另加别名冲突反例（§5）与编辑保真正例（§6）。
