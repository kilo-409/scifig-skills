# Graphical Abstract（图形摘要）— 使用与方法说明

可被 Agent 调用的 Skill：从科研材料生成或编辑期刊图形摘要，交付可编辑 SVG、可提取文字的 PDF、
PNG 预览，并做画布/字数/字号/缺字/确定性检查与"改动即重绘、元素不丢不重排"的编辑。

## 目录

- `SKILL.md` — Skill 入口（YAML frontmatter + 完整工作流与字段参考）。
- `graphical_abstract.py` — 唯一运行脚本（Python 3 + matplotlib + numpy + ft2font）。
- `examples/ga_spec.json` — 最小调用示例（Elsevier 四面板催化级联）。
- `VERIFICATION.md` — 正例与反例实测记录。

## 依赖

Python 3.8+；`numpy`、`matplotlib`（含 `ft2font` 字形查询）；`pdftotext`（poppler）；
CJK 字体（Noto Sans CJK / Droid Sans Fallback，运行时自动注册）。

## 运行方式

```bash
python3 graphical_abstract.py render      --spec spec.json --out out/ --name figure
python3 graphical_abstract.py verify      --spec spec.json --svg out/figure.svg --pdf out/figure.pdf
python3 graphical_abstract.py roundtrip   --spec spec.json --svg out/figure.svg
python3 graphical_abstract.py determinism --spec spec.json --out out/ --name figure
python3 graphical_abstract.py edit        --spec spec.json --patch patch.json --before out/ --out out2/
```

## 关键方法

1. **期刊预设画布**：内置 Elsevier 132×88 / ACS 86×46 / Wiley 120×40 / Nature 89×89 / Cell 220×110
   （mm），`canvas_preset` 校验声明预设 == 解析画布 == 渲染 SVG 尺寸。
2. **图形摘要结构**：一句话结论 + 3–5 编号面板 + 面板间箭头 + 图例 + 条件脚注，五段 spec 驱动。
3. **字数/字号上限**：`max_conclusion_words` / `max_panel_words` / `min_font_size` 三项护栏。
4. **缺字预检**：`ft2font` 逐字符查 DejaVu Sans + CJK 字体字形覆盖，缺字报 tofu 风险。
5. **字节一致**：`determinism` 渲染两次比 SHA-256，SVG 字节一致才通过。
6. **往返一致 + 导出合规**：SVG 解析回几何/画布；PDF Type42 嵌入保证文字可提取；PNG 预览。

## 适用 / 边界

适用：期刊图形摘要、TOC 图、一图概括流程。
不适用：统计图表数值计算、海报版式、艺术插画；面板内部科学图像需另行提供（见 SKILL.md limits）。
