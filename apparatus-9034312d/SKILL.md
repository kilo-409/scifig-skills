---
name: apparatus-technical-route
description: 从科研材料生成或编辑"实验装置图 + 技术路线图"：装置部件带进出端口、管路按端口到端口连接并区分液/气/固/光/信号/热/数据/真空介质，技术路线按合法 DAG 表达（无环、有起终点、输入输出齐全）。输出可编辑 SVG、可提取文字的 PDF 与 PNG，并做端口/介质/回路合规检查与"改动即重绘、元素不丢不重排"的编辑。当任务要求画实验装置、管路流程图、技术路线、工艺路线，或校验装置连接与路线合法性时使用。
---

# 实验装置与技术路线图（spec 驱动）

本 Skill 把"材料 → 结构化 spec → 可编辑 SVG → PDF/PNG 导出 → 合规校验 → 编辑重绘"串成可复现、可核验链路。图由一份 JSON spec 驱动（**部件 + 端口、管路连接 + 介质、技术路线阶段 + DAG 边、图例**），几何由脚本确定，因此 SVG 能解析回几何与 spec 对齐，编辑只改被点名的元素。

## 何时使用 / 何时不用

- 适用：实验装置图、管路/接线流程图、技术路线图、工艺路线图、阶段依赖图，以及"改一个标签就整张重画"的维护场景。
- 不适用：统计图表数值计算、海报封面版式、艺术插画、论文正文写作。

## 核心能力与判据对应

| 判据 | 实现 |
|-|-|
| 部件有进出端口，连接必须端口到端口 | 每个 `component` 带 `ports`（`side`/`direction`/`medium`），`connection.from/to` 用 `组件id.端口id` 引用；`verify` 检查端口引用、端口未接、端口重复占用 |
| 介质类型可区分并图例说明 | `liquid/gas/solid/light/signal/heat/data/vacuum` 八种介质各配色 + 线型，连接按介质着色，图例自动生成 |
| 技术路线是合法 DAG | `route_edges` 构成 DAG：`verify` 检查无环（回路非法）、有起点终点、非源/汇阶段输入输出齐全 |
| 可编辑源文件与导出 | SVG 为真实 `<text>`/矢量；PDF 用 Type42 嵌入 + 自动 CJK 字体，`pdftotext` 可抽取；PNG 供预览 |
| 反例可被检查抓到 | 内置 端口未接/回路非法/介质不匹配/重复占用/悬空引用 等检查，全部可触发失败 |

## 输入输出

- 输入（运行时由平台提供）：`/input/case.json`、`/input/task.md`（含 `output_contract` 字段）、材料文件本体（PDF/文本/数据表）。**必须读真实文件，不得凭标签猜内容。**
- 中间产物（写在 `/app/work/`）：结构化 `spec.json`、补丁 `patch.json`。
- 最终交付（写在 `/app/output/`）：`*.svg`、`*.pdf`、`*.png`、`spec.json`、`result.json`。

## 工作流

脚本 `apparatus.py` 与本 SKILL.md 同目录（安装后即 `/skills/weekly-skill/apparatus.py`，下称 `SCHEMATIC`）。

### Step 0 — 读任务与契约
读 `/input/task.md` 与 `/input/case.json`：记下 `case_id`、`output_contract` 全部字段、材料路径、画布/导出约束。

### Step 1 — 抽取并写 spec
读材料本体，抽取并写入 `spec.json`：

1. **装置部件 → components**：每个部件一个 `id`+`label`，并声明它的**进出端口** `ports`（`side`: left/right/top/bottom，`direction`: in/out/bidir，`medium`: 该端口承载的介质）。用材料原文用词，不杜撰设备名/参数。
2. **管路 → connections**：`from`/`to` 写成 `组件id.端口id`（端口到端口）；`medium` 标明介质；不要悬空引用、不要一个端口接两根管（除非明确分流，应加三通部件）。
3. **介质 → media**：缺省已内置八种介质配色；需要时覆盖。凡用到的介质都会进图例。
4. **技术路线 → stages + route_edges**：每个阶段一个 `id`+`label`；阶段间依赖写 `route_edges`；起点标 `is_source:true`、终点标 `is_sink:true`。**必须无环**、有起终点、中间阶段输入输出齐全。
5. **图例 → legend**：位置可省（自动生成），或用 `legend.x/y` 指定。

坐标 `x/y` 单位 mm，字体/线宽单位 pt；显式给坐标以保证精确版面与"移动/换色不重排"。

### Step 2 — 渲染
```bash
python3 SCHEMATIC render --spec spec.json --out /app/output --name figure
```
产出 `figure.svg/.pdf/.png`。

### Step 3 — 校验（必须 PASS 才交付）
```bash
python3 SCHEMATIC verify --spec spec.json --svg /app/output/figure.svg --pdf /app/output/figure.pdf
```
`verify` 覆盖：端口引用、端口未接、端口重复占用、介质一致性、DAG 无环、DAG 起终点、DAG 输入输出齐全、裁切、文字溢出、节点重叠、SVG 往返对齐、PDF 文字可提取。按 `issues` 逐条修 spec 后重跑。

### Step 4 — 编辑（任务要求修改时）
把编辑意图写成 `patch.json`（`set_label`/`move`/`recolor`/`add`/`remove`），然后：
```bash
python3 SCHEMATIC edit --spec spec.json --patch patch.json \
  --before /app/output --out /app/output_edited --name figure_edited
```
`edit_report` 证明 `lost_elements` 为空、`changed_untouched` 为空（未点名元素逐字节不变 = 不重排）、连线随移动部件重新吸附端口。

### Step 5 — 写 result.json
写入 `/app/output/result.json`：`case_id` + `output_contract` 全部字段 + `status`（complete/partial）+ `sources`（元素↔材料句子/数据行对应）+ `verification`（`verify`/`edit_report` 原样粘贴）+ `uncertainty` + `change_records`。

## spec 字段参考

```jsonc
{
  "schema_version": "2.0",
  "meta": {"title":"...", "source":"材料文件与段落", "version":1, "units":"mm"},
  "canvas": {"width":180, "height":160, "margin":6, "background":"#ffffff"},
  "media": { "liquid": {"color":"#1f77b4", "style":"solid"} },   // 可选覆盖
  "components": [
    {"id":"pump", "label":"Pump", "shape":"box|rounded_box|ellipse|circle|pill|diamond",
     "x":64, "y":40, "w":22, "h":16, "fill":"#eef2f7", "stroke":"#33475b",
     "ports":[
       {"id":"in",  "name":"in",  "side":"left",   "offset":0, "direction":"in",  "medium":"liquid"},
       {"id":"out", "name":"out", "side":"right",  "offset":0, "direction":"out", "medium":"liquid"}
     ]}
  ],
  "connections": [
    {"id":"c1", "from":"tank.out", "to":"pump.in", "medium":"liquid", "label":"feed", "arrow":true}
  ],
  "stages": [
    {"id":"s1", "label":"Sample collection", "shape":"rounded_box", "x":40, "y":132, "w":30, "h":16,
     "is_source":true, "inputs":[], "outputs":[]}
  ],
  "route_edges": [ {"id":"r1", "from":"s1", "to":"s2", "label":"extract"} ],
  "labels": [ {"id":"title", "text":"图题", "x":90, "y":118, "anchor":"center", "font_size":10, "bold":true} ],
  "legend": {"x":null, "y":null}
}
```

- 端口 `side` 决定其在部件边界的位置，`offset`（mm）沿该边偏移；`direction` 决定方向标记。
- 端口标记 `optional:true` 表示可空接（排气/排空/预留口），否则 `verify` 会报"未接"。
- 介质八类：`liquid/gas/solid/light/signal/heat/data/vacuum`，颜色线型见脚本 `MEDIA_DEFAULT`。
- 阶段 `is_source`/`is_sink` 表示外部输入/输出端；`inputs`/`outputs` 为可选的语义标注（留空列表即"完整"，省略则按入/出度判定）。

## 端口与介质语义（抽取时判对）

- `direction:"in"` 进料/输入口，`"out"` 出料/输出口，`"bidir"` 双向口。
- 介质对不上会误判：进料是液体就写 `liquid`，冷却水/蒸汽写 `heat`，尾气写 `gas`，粉末/颗粒写 `solid`，光路写 `light`，电控/传感写 `signal`，计算机/仪表写 `data`，负压抽吸写 `vacuum`。
- **装置回路（回流/循环）是允许的**（如回流冷凝）；"回路非法"只针对 `route_edges` 的技术路线 DAG，二者不要混淆。

## 常见失败与修复

- **端口未接**：`[port_unconnected]` → 补一根 `connection` 接到该端口，或若本就空接，给端口加 `"optional":true`。
- **重复占用**：`[port_occupancy]` → 一个端口接了两根管，通常要加一个三通/汇合部件。
- **介质不匹配**：`[medium_consistency]` → 修正 `connection.medium` 或 `port.medium`，使二者一致。
- **悬空引用**：`[port_reference]` → `from/to` 必须指向真实存在的 `组件id.端口id`。
- **回路非法**：`[dag_cycle]` → 技术路线阶段依赖出现环，去掉回边或把循环拆成带反馈标注的合法 DAG。
- **起终点缺失**：`[dag_ends]` → 至少一个 `is_source` 起点与一个 `is_sink` 终点。
- **输入/输出不齐**：`[dag_completeness]` → 中间阶段缺入边或出边，补边或标 `is_source`/`is_sink`。

## 异常处理与 limits（诚实报告）

- 材料缺失/无法判断：`status=partial`，`uncertainty` 写明缺什么，**不编造设备名/介质/参数**。
- 描述矛盾（如材料说进料是气体、图里标液体）：以材料正文为准，矛盾点写入 `uncertainty`。
- 字体缺失/导出失败：读报错，换字体或降级为纯 SVG，`uncertainty` 注明。
- **本 Skill 不做的领域语义校验（如实声明）**：不检查"缺阀门/缺安全阀/管径压降/设备选型/阀门类型/泵下游是否需止回阀"等化工设计规则；不自动画正交走线（连接为端口到端口直线）；不校验部件内部结构。若案例要求这些，标记为 `partial` 并在 `limits` 说明。

## 最小调用示例

见 `examples/apparatus_spec.json`（连续进料反应装置 + 三步分析路线，**仅示意接口，不冒充正式案例答案**）。运行：

```bash
python3 SCHEMATIC render --spec examples/apparatus_spec.json --out /app/work/example --name example
python3 SCHEMATIC verify --spec examples/apparatus_spec.json \
  --svg /app/work/example/example.svg --pdf /app/work/example/example.pdf
```

## 边界与限制

- 自动布局：无坐标时部件按网格、路线按简单分层放置；复杂版面建议显式坐标。
- 文字宽度用字形启发式估计（CJK≈1.0 em、ASCII≈0.62 em），用于自适应尺寸与溢出检查。
- PDF 的 CJK 依赖运行时 CJK 字体（脚本自动探测 Noto/Droid）；无 CJK 字体时 SVG 仍正确、PDF 文字缺失并如实报出。
- 不负责统计图表数值计算；数据映射由 Agent 写入 spec `meta` 并在 `result.json.sources` 说明。
