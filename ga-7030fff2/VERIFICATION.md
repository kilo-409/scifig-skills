# 验证记录（图形摘要 · 正例 + 反例实测）

本文件记录 `graphical_abstract.py` 各能力的**实际运行结果**。每条检查配正例（应通过）与反例
（故意做错，应报错），反例证明"画布尺寸与预设不符 / 字号过小 / 缺字变豆腐块"会被检查抓到。

## 运行环境

- Python 3.12.4，numpy，matplotlib（`pdf.fonttype=42`，自动注册 Noto/Droid CJK 字体）
- `pdftotext`（poppler）；字形覆盖检查用 matplotlib `ft2font`（DejaVu Sans + CJK 字体）
- 脚本 `submission-ga/graphical_abstract.py`；示例 `examples/ga_spec.json`

## 1. 正例：Elsevier 四面板催化级联

spec：`journal=Elsevier`（132×88 mm）、一句话结论、4 个编号面板、3 条面板间箭头、2 条图例、
1 条条件脚注。

```bash
python3 graphical_abstract.py render --spec examples/ga_spec.json --out out/ --name ga_spec
python3 graphical_abstract.py verify --spec examples/ga_spec.json --svg out/ga_spec.svg --pdf out/ga_spec.pdf
python3 graphical_abstract.py roundtrip --spec examples/ga_spec.json --svg out/ga_spec.svg
python3 graphical_abstract.py determinism --spec examples/ga_spec.json --out out/ --name ga_spec
```

实测：

- `verify` → `status: PASS`，`n_issues: 0`（9 项检查 + roundtrip + pdf_text 全过）。
- `roundtrip` → `ok: true`，panels 4/4，**解析出的 SVG 画布 = [132.0, 88.0] mm，与 Elsevier 预设一致**。
- `pdf_text` → `ok: true`，`n_chars: 513`（pdftotext 抽到结论、4 个面板标题、图例、脚注全部文字）。
- `determinism` → `svg_byte_identical: true`（两次渲染 SHA-256 完全一致）。
- `render` 打印 `journal: Elsevier`、`canvas: {width:132.0, height:88.0}`，声明与实画一致。

## 2. 反例：画布尺寸与预设不符被抓到

`journal=Elsevier` 但显式 `canvas={width:200, height:100}`：

实测 `verify` → `status: FAIL`，退出码 1：

```
[canvas_preset] canvas (200 x 100 mm) does not match journal preset 'Elsevier' (132 x 88 mm)
```

## 3. 反例：字号过小被抓到

把面板 `p1` 的 `title_font_size` 设为 4.0pt（低于 `rules.min_font_size=6`）：

实测 `verify` → `status: FAIL`，退出码 1：

```
[panel_font_size] panel 'p1' title font 4.0pt < min 6.0pt (font too small)
```

## 4. 反例：缺字变豆腐块被抓到

脚注追加生僻字符 `🜁`（U+1F701，DejaVu Sans 与 Noto CJK 均无此字形）：

实测 `verify` → `status: FAIL`，退出码 1：

```
[missing_glyph] missing glyph for character '🜁' (U+1F701) -> tofu risk
```

（补充：常用科学字形 ² ³ ¹ ⁸ ₃ ₀ µ ± × → ° α ℃ √ ≥ 均确认被 DejaVu Sans 覆盖，不会被误报。）

## 5. 正例：编辑（改文字 / 移动 / 换色）不丢元素、不重排

补丁：`p3` 改文字 `Cascade (3 steps)`、`p2` 上移 6 mm、`p4` 换色：

实测 `edit_report`（元素数 7 → 7，4 面板 + 3 箭头）：

```
ok: true
lost_elements: []
changed_untouched: []          # 未点名元素逐字节不变 = 不重排
changed_touched: [panel:p2, panel:p3, panel:p4]
```

## 结论

- 判据"期刊预设画布 / 一句话结论+编号面板+箭头+图例+脚注 / 字数字号上限 / 缺字预检 / 字节一致"
  均有正例实测通过；
- 验收要求的三个反例（画布不符 §2、字号过小 §3、缺字豆腐块 §4）均实测 `status: FAIL` 且退出码 1；
- 编辑保真也有实测（§5）。
