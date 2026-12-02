# 科研示意图生成与编辑（spec 驱动）— 使用与方法说明

这是一个可被 Agent 调用的 Skill：从科研材料生成或编辑"结构化 spec 驱动"的科研示意图，
交付可编辑 SVG、可提取文字的 PDF、PNG 预览，并提供往返几何校验、导出合规检查与
"改动即重绘、元素不丢不重排"的外科式编辑。

## 目录

- `SKILL.md` — Skill 入口（YAML frontmatter + 完整工作流与字段参考）。
- `schematic.py` — 唯一运行脚本（Python 3 + matplotlib + numpy，标准库解析 SVG）。
- `examples/pathway_spec.json` — 最小调用示例（受体信号级联，仅示意接口）。
- `VERIFICATION.md` — 正例与反例的实测记录。

## 依赖

- Python 3.8+；`numpy`、`matplotlib`（均属平台 `scientific-python` 预装）。
- `pdftotext`（poppler，平台 `pdf-text-tool`），用于 PDF 文字可提取检查。
- CJK 字体（Noto Sans CJK / Droid Sans Fallback / 文鼎），脚本运行时自动探测并注册，
  用于中文标签的 PDF 可提取渲染（Type 42 嵌入）。

## 运行方式

```bash
# 渲染（spec -> SVG/PDF/PNG）
python3 schematic.py render --spec spec.json --out out/ --name figure

# 全部合规检查（裁切/溢出/悬空/重叠/图例/分组/往返/PDF文字）
python3 schematic.py verify --spec spec.json --svg out/figure.svg --pdf out/figure.pdf

# 单独往返几何比对
python3 schematic.py roundtrip --spec spec.json --svg out/figure.svg

# 外科式编辑（改文字/移动/换色/增删，证明不丢元素、不重排）
python3 schematic.py edit --spec spec.json --patch patch.json \
  --before out/ --out out_edited/ --name figure_edited

# 查看自动布局结果
python3 schematic.py layout --spec spec.json
```

## 关键方法

1. **结构化 spec 驱动**：图由 `nodes`（图元）、`edges`（连接）、`labels`（标注）、
   `groups`（分组）、`legend`（图例）五类 JSON 元素驱动；渲染脚本确定性地计算几何，
   文字为真实 `<text>`，不是贴位图。
2. **往返一致**：SVG 每个元素带 `data-id`/`data-kind` 与可解析几何属性，
   `roundtrip` 解析回几何并与 spec 逐项对齐（容差 0.05 mm）。
3. **导出合规**：PDF 用 Type 42 字体嵌入保证文字可提取，`verify` 用 `pdftotext`
   核对每个节点/标注文字；同时做裁切、文字溢出、连线悬空、节点重叠、图例一致性检查。
4. **编辑保真**：布局是绝对坐标、初次布局后冻结；`edit` 只改被点名的元素，
   `edit_report` 逐元素比对两版 SVG，证明"未点名元素逐字节不变、元素不丢失、连线保持吸附"。

## 适用场景 / 边界

适用：机制图、信号通路、结构关系图、层级包含图、流程时序图及其后续维护。
不适用：统计图表的数值计算与统计方法、海报封面版式、艺术插画、论文正文写作。

边界与限制详见 `SKILL.md` 末尾（自动布局策略、文字宽度启发式估计、CJK 字体依赖、
不负责统计计算）。
