# 实验装置与技术路线图（spec 驱动）— 使用与方法说明

可被 Agent 调用的 Skill：从科研材料生成或编辑实验装置图与技术路线图，交付可编辑 SVG、
可提取文字的 PDF、PNG 预览，并做端口/介质/回路合规检查与"改动即重绘、元素不丢不重排"的编辑。

## 目录

- `SKILL.md` — Skill 入口（YAML frontmatter + 完整工作流与字段参考）。
- `apparatus.py` — 唯一运行脚本（Python 3 + matplotlib + numpy）。
- `examples/apparatus_spec.json` — 最小调用示例（连续进料反应装置 + 三步分析路线）。
- `VERIFICATION.md` — 正例与反例实测记录。

## 依赖

Python 3.8+；`numpy`、`matplotlib`（平台 `scientific-python` 预装）；`pdftotext`（poppler）；
CJK 字体（Noto Sans CJK / Droid Sans Fallback，脚本运行时自动注册）。

## 运行方式

```bash
python3 apparatus.py render   --spec spec.json --out out/ --name figure
python3 apparatus.py verify   --spec spec.json --svg out/figure.svg --pdf out/figure.pdf
python3 apparatus.py roundtrip --spec spec.json --svg out/figure.svg
python3 apparatus.py edit     --spec spec.json --patch patch.json \
        --before out/ --out out_edited/ --name figure_edited
```

## 关键方法

1. **端口到端口连接**：每个部件声明 `ports`（side/direction/medium），管路 `from/to` 写
   `组件id.端口id`；检查项覆盖端口引用、未接、重复占用。
2. **介质区分 + 图例**：八类介质（液/气/固/光/信号/热/数据/真空）各有颜色+线型，连接按介质着色，
   图例自动生成并核对。
3. **技术路线 DAG 校验**：`route_edges` 做 DFS 判环、起终点检测、输入输出完整性检查。
4. **往返一致与导出合规**：SVG 每元素带 `data-id/data-kind` 可解析回几何；PDF 用 Type42 嵌入保证
   文字可提取；同时做裁切/溢出/重叠检查。
5. **编辑保真**：绝对坐标冻结，`edit` 只改被点名元素，`edit_report` 证明不丢元素、不重排、连线重新吸附。

## 适用 / 边界 / limits

适用：实验装置图、管路流程图、技术路线图、工艺路线图。
不适用：统计图表数值计算、海报版式、艺术插画、论文正文。

明确不做（已写入 SKILL.md limits）：缺阀门/阀门类型/管径压降等化工设计规则校验；正交走线；
部件内部结构。详见 `SKILL.md` 末尾。
