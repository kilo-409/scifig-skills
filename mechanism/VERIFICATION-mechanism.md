# 实测记录（生物机制图扩展层）

2026-12-02 本机实测。数字取自各次运行的 `result.json` / `checks/checks.json` / `source/naming.json`。

| 场景 | status | checks | 画布 | 关键证据 |
|---|---|---|---|---|
| TNF–NF-κB 通路（11 实体 / 12 边 / 4 区室，含反馈环） | success | pass | 180 × 211.5 mm | PDF 12/12 标签可读回；SVG 含 2 处 italic（IL6、TNF 基因） |
| 受体移出膜组 | success | warn | — | layout.membrane_occupancy: membrane 'G2' has no receptor drawn on it |
| 基因实体写成 TNF protein | success | pass | — | naming 警告：typed as gene but labelled as a protein |
| 实体配色未进图例 | success | warn | — | encoding.color_coverage: #009e73 missing from the legend |
| 两种关系同头型同色同线型 | partial | fail | — | relations.glyph_collision: 'activate' and 'promote' share the same glyph |
| 别名 + 物种前缀 | success | pass | — | TNF-alpha → hTNF（alias + species_prefix 命中） |

## 主链路（TNF–NF-κB）

四个区室按行布局自上而下（胞外 → 膜 → 胞质 → 核）；受体 TNFR1 居中于双层条带；
TRAF2→RIP1 泛素化、IKK→IκBα 磷酸化、IκBα→NF-κB 抑制、IκBα→蛋白酶体降解、NF-κB→IL6/TNF 转录、
TNF 基因→胞外 TNF 的反馈回边，均以不同头型/线型/圆标区分。基因名 IL6、TNF 以真斜体渲染（PDF 内嵌 NotoSans-Italic）。

22 项检查（15 项导出/版面 + 7 项生物层）全部 pass；PDF 文本层 12/12 标签可读回；
`source/naming.json` 记录每个实体的命名规则命中情况（gene_italic / species_prefix / alias:*）。

## 未覆盖

1. 平台 3 个固定案例未在本地运行，本文不声称任何平台分数。
2. 未实现细胞器嵌套（如线粒体内的反应），区室目前是并列横向带。
3. 膜蛋白只有一种画法，未区分单次跨膜与多次跨膜。
4. 反馈环只判定是否存在回路，未校验回路极性是否与材料描述一致。
5. 实体 >25 个时行内折行可能产生较多交叉，未做交叉最小化的全局优化。
