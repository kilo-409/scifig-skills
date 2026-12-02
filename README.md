# Science-Knights 科研绘图 Skills

两个面向 Agent 的科研绘图 Skill，用于「科研示意图生成与编辑」与「科研数据图表生成与编辑」赛题。
每个 Skill 都是一条可执行的流水线：**材料/数据 → 图稿 → 合规导出 → 可复核证据**。

| 目录 | Skill | 解决的问题 |
|---|---|---|
| [`schematic/`](schematic/) | `scientific-figure-schematic` | 从论文/文字材料画机制图、通路图、流程图：实体与关系类型化，引文回查，分层可编辑 SVG |
| [`data-chart/`](data-chart/) | `source-value-chart` | 从数据表画柱/线/散点/箱线/热图与多面板图：每个图元记录源行列，导出后从 SVG 反读校验数值 |
| [`mechanism/`](mechanism/) | `biological-mechanism-pathway` | 从论文材料画生物机制图、通路图：基因/蛋白命名规范、相互作用语义、跨膜与区室位置、编码图例 |
| [`apparatus/`](apparatus/) | `apparatus-technical-route` | 实验装置图与技术路线图：部件端口、按介质区分的管路、步骤编号、阶段目标/输入/产出/依赖 |
| [`ga/`](ga/) | `graphical-abstract` | 单页图形摘要：期刊预设画布、一句话结论、3–5 面板、字数与字号护栏、缺字预检、字节级可复现 |
| [`template/`](template/) | `academic-template-conform` | 模板套用：读外部母版/版式/占位符并按字节继承，占位符真实接线、版心与字号阶梯、图片等比、导出字体如实上报 |
| [`brief/`](brief/) | `academic-talk-planning` | 汇报内容组织：可检验目标、听众先验、叙事阶段、证据强度与原文措辞比对、时间预算、问答库与备用页，输出 deck + 讲稿问答单 |
| [`deck-edit/`](deck-edit/) | `academic-deck-edit` | 学术 PPT 生成与编辑：读起始 pptx、按 op 改写、revision 快照与回退、母版哈希不动、术语与图号护栏 |
| [`ppt/`](ppt/) | `paper-to-academic-deck` | 论文转学术 PPT：零依赖 OOXML 写 pptx（母版/版式/备注），每页主张+来源+讲稿，LibreOffice 渲染验证 |

两者共用同一套主张：**图上的每个元素都要能追到来源**（原文的句子，或表格的某行某列），
**交付物必须同时包含可编辑源文件与合规导出件**，**检查结果要能被他人在不看代码的情况下复核**。

## 快速验证

无需任何案例材料，两个 Skill 都自带一个最小示例（`examples/`，明确标注 EXAMPLE ONLY）：

```bash
# 机制图
cd schematic/scripts
python3 run.py --input ../examples/example_case --out /tmp/ex1 \
        --spec ../examples/example_case/spec.json --formats svg,pdf,png

# 数据图表
cd ../../data-chart/scripts
python3 run_chart.py --input ../examples/example_case --out /tmp/ex2 \
        --spec ../examples/example_case/spec.json --formats svg,pdf,png
```

# 生物机制图
cd ../../mechanism/scripts
python3 run.py --input ../examples/example_tnfa --out /tmp/ex3 --spec ../examples/example_tnfa/spec.json --formats svg,pdf,png

预期：`schematic` `status=success` 且 15 项检查 `pass`；`data-chart` 图元反读 `6/6`；
`mechanism` 22 项检查 `pass`（含受体居中于膜、反馈环标记、配色双向覆盖）。

## 依赖

Python ≥3.9、matplotlib ≥3.6、pandas、numpy、Pillow；可选 openpyxl（xlsx）、fontTools（中文字体抽取）、poppler-utils（PDF）。

```bash
pip install matplotlib pandas numpy pillow openpyxl fonttools
apt-get install -y poppler-utils fonts-noto-cjk
```

## 设计要点（为什么这样做图）

1. **图是数据的投影，不是画出来的像素。** 机制图的节点/边、数据图的柱/点都由结构化 spec 或源表驱动，改一个字不必重画整张图。
2. **错误要被机器拦住。** 机制图查：每条边是否有原文依据、极性是否与引文矛盾、数字是否真的出现在材料里。数据图查：图元能否从导出件反读回源值、图例与系列是否一一对应、单位与表头是否一致。
3. **可编辑是可维护的前提。** SVG 保留 `<text>` 与分层结构，每个图元有稳定 id（`node-E1`、`mark-m1_s0_p3`），改标签、换字体、单独调色都在分钟级完成。

## 说明

- 两个 Skill 均不含任何正式测试案例的材料或答案；`examples/` 下的内容为公开教科书知识的浓缩示例，用于演示接口。
- 仓库内所有文件均为 UTF-8 文本（.md / .py / .json / .csv / .svg）。渲染出的 PDF/PNG/TIFF 由脚本在运行时生成，不入库。

## 许可

示例代码与文档以 MIT 许可提供；示例材料为公开教科书知识，不含第三方受版权保护的内容。
