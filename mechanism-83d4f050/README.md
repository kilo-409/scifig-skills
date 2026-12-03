# 生物机制图 / 通路图 — 使用与方法说明

可被 Agent 调用的 Skill：从科研材料生成或编辑生物机制图/通路图，交付可编辑 SVG、可提取文字的 PDF、
PNG 预览，并做"激活抑制不画反 / 基因斜体蛋白正体 / 别名统一 / 反馈极性 / 分区归属"检查与
"改动即重绘、元素不丢不重排"的编辑。

## 目录

- `SKILL.md` — Skill 入口（YAML frontmatter + 完整工作流与字段参考）。
- `mechanism.py` — 唯一运行脚本（Python 3 + matplotlib + numpy）。
- `examples/mechanism_spec.json` — 最小调用示例（EGFR-MAPK-STAT 通路 + 负反馈）。
- `VERIFICATION.md` — 正例与反例实测记录。

## 依赖

Python 3.8+；`numpy`、`matplotlib`；`pdftotext`（poppler）；CJK 字体（Noto Sans CJK / Droid，自动注册）。

## 运行方式

```bash
python3 mechanism.py render    --spec spec.json --out out/ --name figure
python3 mechanism.py verify    --spec spec.json --svg out/figure.svg --pdf out/figure.pdf
python3 mechanism.py roundtrip --spec spec.json --svg out/figure.svg
python3 mechanism.py edit      --spec spec.json --patch patch.json --before out/ --out out2/
```

## 关键方法

1. **实体—关系语法**：9 种关系各有可区分画法（→/⊥/→P/→Ub/→○虚线/●/✂），图例自解释。
2. **命名规则**：`type=gene` 自动斜体、`type=protein` 自动正体；`species` 前缀字典校验；`aliases` 一名一实体。
3. **膜结构与分区**：region/membrane 两类分区，实体归属校验，转位关系跨分区。
4. **反馈环可读**：关系图 SCC 检测环，环内至少一条边带 `polarity`。
5. **往返一致 + 导出合规**：SVG 解析回几何/斜体/关系画法；PDF Type42 嵌入保证文字可提取；PNG 预览。

## 适用 / 边界

适用：信号通路、代谢/调控网络、蛋白互作、膜受体与分区示意、反馈环。
不适用：统计图表数值计算、三维结构渲染、艺术插画；分子细节需材料明示（见 SKILL.md limits）。
