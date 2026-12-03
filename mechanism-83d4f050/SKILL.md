---
name: biological-mechanism-pathway
description: 从科研材料生成或编辑"生物机制图/通路图（signaling pathway / mechanism diagram）"：膜结构与分区（膜外/膜内/细胞器）、实体（基因/蛋白/分子）带物种前缀与别名统一、激活/抑制/修饰(磷酸化)/降解/转位/结合等关系各有可区分画法并带自解释图例、反馈环标极性，并做"激活抑制不画反/基因斜体蛋白正体/别名不冲突/反馈有极性/实体在所属分区内"的校验。当任务要求画信号通路、机制图、调控网络、蛋白互作图时使用。
---

# 生物机制图与通路图（spec 驱动）

本 Skill 把"材料 → 结构化 spec → 可编辑 SVG → PDF/PNG → 合规校验 → 编辑重绘"串成可复现链路。
图由 JSON spec 驱动（**分区/膜 + 实体 + 关系 + 图例**），几何由脚本确定性生成，
因此"声明即所得"，编辑不重排。

## 何时使用 / 何时不用

- 适用：信号通路、代谢/调控网络、蛋白互作、膜受体与分区示意、反馈环。
- 不适用：统计图表数值计算、三维结构渲染、艺术插画。

## 核心能力与判据对应

| 判据 | 实现 |
|-|-|
| 实体—关系语法，各有可区分画法 | `RELATION_KINDS` 内置 9 种关系：activation(→)、inhibition(⊥)、phosphorylation(→P)、modification(→●)、ubiquitination(→Ub)、degradation(→○虚线)、translocation(→虚线)、binding(●)、cleavage(✂)；图例自动列出所有用到的关系画法（自解释） |
| 命名规则：基因斜体、蛋白正体 | `entity.type=gene` 自动斜体、`protein` 自动正体；`gene_italic` 校验两者不颠倒 |
| 物种前缀、别名统一 | `entity.species`（Hs/Mm/Sc…）+ `entity.aliases`；`species_prefix` 校验前缀已知、`alias_unification` 校验别名不冲突（一名一实体） |
| 膜结构与分区 | `compartments`（region/membrane 两类）+ `compartment_membership` 校验实体在其所属分区内；转位关系跨分区 |
| 反馈环可读 | `feedback_polarity`：关系图中的环（SCC）至少一条边带 `polarity: positive/negative`，环的正负号可读 |
| 激活/抑制不画反 | `relation_semantics`：`kind` 与 `label` 语义一致（activation 不能配 "inhibits"，inhibition 不能配 "activates"） |
| 可编辑源与导出 | SVG 真实 `<text>`/矢量；PDF Type42 + 自动 CJK 字体；PNG 预览 |

## 输入输出

- 输入：`/input/case.json`、`/input/task.md`（含 `output_contract`）、材料文件本体。**读真实文件，不凭标签猜内容。**
- 中间产物（`/app/work/`）：`spec.json`、`patch.json`。
- 最终交付（`/app/output/`）：`*.svg`、`*.pdf`、`*.png`、`spec.json`、`result.json`。

## 工作流

脚本 `mechanism.py` 与本 SKILL.md 同目录（安装后 `/skills/weekly-skill/mechanism.py`，下称 `MECH`）。

### Step 0 — 读任务与契约
读 `/input/task.md` 与 `/input/case.json`：记 `case_id`、`output_contract` 字段、材料路径。

### Step 1 — 抽取并写 spec
1. **分区/膜 → `compartments`**：膜外(extracellular)、膜(membrane，薄带)、膜内/细胞质(cytoplasm)、细胞器(如 nucleus/ER/Golgi/mitochondria)。膜用 `type:"membrane"` 薄带，区域用 `type:"region"`。
2. **实体 → `entities`**：`id`+`name`(符号)+`type`(gene/protein/molecule/complex/receptor)+`species`(物种前缀)+`aliases`+`compartment`+坐标。基因用 `type:"gene"`（自动斜体），蛋白用 `type:"protein"`（正体）；同一基因/蛋白的别名只出现在一个实体上。
3. **关系 → `relations`**：`from/to` 指向真实实体，`kind` 用九种之一，`label` 写动词（activates/inhibits/phosphorylates/…），`label` 语义必须与 `kind` 一致。
4. **反馈环 → `polarity`**：凡构成环（正/负反馈）的关系，至少一条边写 `polarity:"positive"|"negative"`。
5. **图例 → `legend`**：可省略（自动按用到的关系生成自解释图例）；也可显式指定 `entries`。

坐标 mm、字体 pt；显式给 `x/y`（及可选的 `w/h/shape`）保证精确版面。

### Step 2 — 渲染
```bash
python3 MECH render --spec spec.json --out /app/output --name figure
```
产出 `figure.svg/.pdf/.png`。

### Step 3 — 校验（PASS 才交付）
```bash
python3 MECH verify --spec spec.json --svg /app/output/figure.svg --pdf /app/output/figure.pdf
```
覆盖：relation_semantics、gene_italic、alias_unification、species_prefix、compartment_membership、
feedback_polarity、relation_reference、legend_consistency、clipping、node_overlap、roundtrip（含斜体与关系画法一致）、pdf_text。

### Step 4 — 编辑与 result.json
编辑用 `patch.json`（`set_label/move/recolor/add/remove`）+ `MECH edit ...`，`edit_report` 证明不丢元素、不重排（连接实体的关系会随移动重新锚定）。
最后写 `/app/output/result.json`：`case_id` + `output_contract` 全字段 + `status` + `sources` + `verification`（`verify`/`edit_report` 原样粘贴）+ `uncertainty` + `change_records`。

## spec 字段参考

```jsonc
{
  "schema_version": "4.0",
  "meta": {"title":"...", "source":"材料文件与段落", "declared_species":["Hs"], "version":1},
  "canvas": {"width":180, "height":140, "margin":5},
  "compartments": [
    {"id":"extracellular","label":"Extracellular","type":"region","x":5,"y":5,"w":170,"h":24,"fill":"#e8f4fd","stroke":"#4a90d9"},
    {"id":"membrane","label":"Plasma membrane","type":"membrane","x":5,"y":29,"w":170,"h":8,"fill":"#fff3cd","stroke":"#b58900"},
    {"id":"cytoplasm","label":"Cytoplasm","type":"region","x":5,"y":37,"w":170,"h":55},
    {"id":"nucleus","label":"Nucleus","type":"region","x":55,"y":92,"w":120,"h":43}
  ],
  "entities": [
    {"id":"egfr","name":"EGFR","type":"protein","species":"Hs","aliases":["ERBB1","HER1"],
     "compartment":"membrane","x":60,"y":33,"w":24,"h":12,"shape":"rounded_box"},
    {"id":"myc","name":"MYC","type":"gene","species":"Hs","compartment":"nucleus","x":140,"y":112,"w":22,"h":12}
  ],
  "relations": [
    {"id":"r1","from":"egf","to":"egfr","kind":"binding","label":"binds"},
    {"id":"r2","from":"egfr","to":"mapk","kind":"activation","label":"activates"},
    {"id":"r3","from":"mapk","to":"stat3","kind":"phosphorylation","label":"phosphorylates"},
    {"id":"r6","from":"mapk","to":"egfr","kind":"inhibition","label":"negative feedback","polarity":"negative"}
  ]
}
```

- 关系 `kind` 与画法：activation → 实线箭头；inhibition → 实线⊥；phosphorylation → →P；modification → →●；
  ubiquitination → →Ub；degradation → →○虚线；translocation → →虚线；binding → ●；cleavage → ✂。
- 物种前缀字典内置 Hs/Mm/Rn/Sc/Sp/Ec/Dm/Ce/At/Dr/Xl；其他前缀需写进 `meta.declared_species`。
- `entity.type` 取值：gene(斜体)/protein(正体)/molecule/complex/receptor/process。

## 常见失败与修复

- **抑制与激活画反**：`[relation_semantics]` → 改 `kind` 或改 `label`，使两者语义一致。
- **基因未斜体**：`[gene_italic]` → 该实体 `type` 改为 `gene`（或去掉 `italic:false` 覆盖）。
- **反馈极性未标注**：`[feedback_polarity]` → 环内至少一条边加 `polarity:"positive"|"negative"`。
- **别名冲突**：`[alias_unification]` → 每个别名只归属一个实体；同义别名用 `aliases` 列表挂在同一实体上。
- **实体在分区外**：`[compartment_membership]` → 改实体坐标或分区边界。
- **图例缺项**：`[legend_consistency]` → 关系用到的 `kind` 都应在图例出现（省略 legend 时自动补全）。

## 异常处理与 limits

- 材料缺失/关系不明确：`status=partial` + `uncertainty`，不编造激活/抑制方向。
- 物种不明确：不写 `species`，在 `uncertainty` 注明。
- 字体缺失/导出失败：读报错，降级为纯 SVG。
- **不做**：自动推断蛋白-蛋白互作的分子细节（需材料明示）；不做动力学/定量模拟；不做代谢流量平衡。

## 最小调用示例

见 `examples/mechanism_spec.json`（EGFR-MAPK-STAT 通路 + 负反馈，**仅示意接口，不冒充正式案例答案**）。运行：

```bash
python3 MECH render --spec examples/mechanism_spec.json --out /app/work/example
python3 MECH verify --spec examples/mechanism_spec.json --svg /app/work/example/mechanism_spec.svg --pdf /app/work/example/mechanism_spec.pdf
python3 MECH roundtrip --spec examples/mechanism_spec.json --svg /app/work/example/mechanism_spec.svg
```

## 边界与限制

- 分区为矩形（region/membrane 薄带），不做自由曲面膜轮廓。
- 反馈极性判定基于关系图的有向环（SCC）；无环图无需极性。
- 文字宽度用字形启发式估计（CJK≈1.0 em、ASCII≈0.62 em）。
- 关系画法为约定符号（→/⊥/P/Ub/○/虚线），图例自解释；符号语义以图例为准。
