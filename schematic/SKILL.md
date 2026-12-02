---
name: scientific-schematic
description: 从科研材料生成或编辑"结构化 spec 驱动"的可编辑科研示意图（机制图/结构关系图/流程图），同步导出可编辑 SVG、可提取文字的 PDF 与 PNG 预览，并做往返几何校验、导出合规检查与"改动即重绘、元素不丢不重排"的外科式编辑。当任务要求把实验流程、结构关系、机制链条、实体关系画成可进论文/答辩/基金本子的图稿，或需要可编辑源文件与合规导出件时使用。
---

# 科研示意图生成与编辑（spec 驱动）

本 Skill 把"材料 → 结构化 spec → 可编辑 SVG → PDF/PNG 导出 → 往返校验 → 编辑重绘"串成一条可复现、可核验的链路。**图不是靠贴位图，而是由一份结构化 JSON spec（图元、连接、标注、分组）驱动**；几何、颜色、文字都由脚本确定性地算出来，因此 SVG 能再解析回几何并与 spec 逐项对齐，编辑时也只改动被点名的元素。

## 何时使用 / 何时不用

- 适用：机制图、信号通路、结构关系图、层级/包含关系图、流程/时序图，以及"改一个标签就整张重画"的维护场景。
- 不适用：统计图表的数值计算与统计方法、海报封面等版式设计、艺术插画、论文正文写作。

## 核心能力与判据对应

| 判据 | 本 Skill 的实现 |
|-|-|
| 由结构化 spec 驱动，非位图 | spec JSON 含 `nodes`(图元)/`edges`(连接)/`labels`(标注)/`groups`(分组)/`legend`(图例)，渲染脚本逐项绘制，文字为真实 `<text>` 与可编辑字体 |
| SVG 往返一致 | `render` 产出的 SVG 每个元素带 `data-id`/`data-kind`，`roundtrip`/`verify` 解析回几何并与 spec 对齐（容差 0.05 mm） |
| PDF 内文字可提取 | PDF 用 Type42 字体嵌入生成，`verify` 用 `pdftotext` 抽取并核对每个节点/标注文字 |
| 支持编辑（改文字/移动/换色） | `edit` 施加外科式补丁并重绘，`edit_report` 证明：元素不丢失、未点名元素逐字节不变（不重排）、连线仍吸附在节点边界 |
| 反例可被检查抓到 | `verify` 内置 裁切/文字溢出/连线悬空/重叠/图例不一致/分组不一致 检查，全部可触发失败 |

## 输入输出

- 输入（运行时由平台提供）：`/input/case.json`（案例标识与材料路径）、`/input/task.md`（任务与 `output_contract` 字段）、以及材料文件本体（PDF/文本/数据表）。**必须读真实文件，不得凭标签猜内容。**
- 中间产物（写在 `/app/work/`）：结构化 `spec.json`、补丁 `patch.json`。
- 最终交付（写在 `/app/output/`）：可编辑 `*.svg`、`*.pdf`、`*.png`、`spec.json`、`result.json`。

## 工作流（严格按序）

脚本 `schematic.py` 与本 SKILL.md 同目录（安装后即 `/skills/weekly-skill/schematic.py`，下称 `SCHEMATIC`）。所有命令用 `python3 SCHEMATIC ...` 执行。

### Step 0 — 读任务与契约
读 `/input/task.md` 与 `/input/case.json`：记下 `case_id`、`output_contract` 的全部字段名（后续 `result.json` 必须包含这些字段 + `case_id`）、材料文件路径、画布/导出参数等约束。

### Step 1 — 抽取并写 spec
读材料文件本体（PDF 用 `pdftotext`/`pdftoppm`，文本/表格直接读），抽取四类事实并写入 `spec.json`（字段见下文"spec 字段参考"）：

1. **实体 → nodes**：每个实体一个 `id` + `label`（用材料原文用词，不得杜撰基因名/浓度/时间点/单位）。可给 `shape`、`role`、`group`、`fill/stroke`。
2. **关系 → edges**：每条关系 `from`/`to` 必须指向真实存在的节点；`kind` 决定箭头语义（见下）；方向、正负调控、包含/并列、上下游必须与材料一致。
3. **层级/分区 → groups**：膜内/膜外、胞质/胞核、上游/下游等用 `groups` 框选成员节点。
4. **图例 → legend**：凡在 edges 里用到的 `kind`，都要有对应 `legend.entries`，颜色/线型与边的实际样式一致。

坐标 `x/y` 单位为 **mm**，字体/线宽单位为 **pt**；`x/y` 缺省时脚本自动分层布局（有环则环形布局），但**评审场景强烈建议给显式坐标**以便精确控制版面与"移动/换色不重排"。

写完后先用 `python3 SCHEMATIC layout --spec spec.json` 检查布局。

### Step 2 — 渲染
```bash
python3 SCHEMATIC render --spec spec.json --out /app/output --name figure
```
产出 `figure.svg`（可编辑源）、`figure.pdf`、`figure.png`。

### Step 3 — 校验（必须跑到 PASS 才交付）
```bash
python3 SCHEMATIC verify --spec spec.json --svg /app/output/figure.svg --pdf /app/output/figure.pdf
```
`verify` 一次性执行并打印 JSON 报告，覆盖：裁切、文字溢出、连线悬空（含 schema 层与几何层）、节点重叠、图例一致性、分组一致性、**SVG 往返几何对齐**、**PDF 文字可提取**。`status != PASS` 时按 `issues` 逐条修 spec，重跑 Step 2–3。

### Step 4 — 编辑（仅当任务要求"修改/编辑"时）
把编辑意图写成 `patch.json`（op 集合），然后：
```bash
python3 SCHEMATIC edit --spec spec.json --patch patch.json \
  --before /app/output --out /app/output_edited --name figure_edited
```
`edit_report` 会证明：`lost_elements` 为空（不丢元素）、`changed_untouched` 为空（未点名元素逐字节不变 = 不重排）、连线随移动节点保持吸附。若任务只需要"从材料画新图"，跳过本步。

### Step 5 — 写 result.json 并收口
把以下内容写入 `/app/output/result.json`（UTF-8）：
- `case_id`、以及 `task.md` 中 `output_contract` 声明的**每一个字段**；
- `status`（`complete` / `partial`），诚实标注；
- `sources`（元素 ↔ 材料位置/句子/数据行 的对应，供复核）；
- `verification`（`verify` 与 `edit_report` 的完整 JSON，原样粘贴）；
- `uncertainty`（无法判断、材料缺失、描述矛盾之处，逐条说明）；
- `change_records`（版本与每次改动）。

可编辑产物（`.svg`/`.pdf`/`.png`/`spec.json`）放在 `/app/output/` 下，与 `result.json` 同层。

## spec 字段参考（JSON）

```jsonc
{
  "schema_version": "1.0",
  "meta": {"title":"...", "source":"材料文件与段落", "source_ref":"...", "version":1, "units":"mm"},
  "canvas": {"width":170, "height":110, "margin":6, "background":"#ffffff"},
  "nodes": [
    {"id":"A", "label":"文字(可 \\n 换行)", "shape":"box|rounded_box|ellipse|circle|pill|diamond",
     "role":"protein|gene|molecule|process|...", "group":"分区id",
     "x":30, "y":30, "w":24, "h":10, "fill":"#eef2f7", "stroke":"#33475b",
     "stroke_width":1.0, "text_color":"#111111", "font_size":7.5, "bold":false, "z":10}
  ],
  "edges": [
    {"id":"e1", "from":"A", "to":"B", "kind":"activation|inhibition|binding|flow|arrow|undirected",
     "direction":"forward", "label":"边注释", "label_pos":0.5,
     "color":"#33475b", "style":"solid|dashed|dotted", "width":1.1,
     "arrow":true, "curvature":0.0}
  ],
  "groups": [
    {"id":"membrane", "label":"分区名", "nodes":["A","B"], "fill":"#f5f7fa",
     "stroke":"#8a97a5", "style":"solid|dashed|dotted", "label_pos":"top", "padding":5}
  ],
  "labels": [
    {"id":"title", "text":"图题", "x":85, "y":10, "anchor":"left|center|right",
     "font_size":11, "bold":true, "color":"#111111"}
  ],
  "legend": {
    "entries":[{"label":"激活","kind":"activation","color":"#33475b","style":"solid"}]
  }
}
```

- 单位：坐标/尺寸 mm；字体 pt；线宽 pt。
- 节点缺省 `w/h` 时按文字自动估计；**显式给 `w/h` 可避免估算误差**。
- 分组隶属以"节点 `group` 字段 ∪ group 的 `nodes` 列表"取并集，两处声明不会冲突。

### 关系方向语义（抽取时务必判对，方向画反=实体关系错）

- `activation`：促进/上调/磷酸化激活/正向因果（箭头）。
- `inhibition`：抑制/下调/负反馈（末端横杠，常配 `style:"dashed"`）。
- `binding`：结合/互作（末端小圆）。
- `flow`：物质/信息/时间流向（箭头）。
- `arrow`：泛指单向（箭头）；`undirected`：无方向（直线）。
- 包含/并列用 `groups` 与布局表达，不要用"连接线"硬连。

## 常见失败与修复（检查清单）

- **文字溢出**：`[text_overflow]` → 加大节点 `w/h` 或缩短 `label`（或减少 `font_size`）。
- **元素裁切**：`[clipping]` → 把节点/标注移进 `canvas` 内（留 `margin`），或加大画布。
- **连线悬空**：`[dangling_edges]` / 校验期 "references unknown node" → `from/to` 必须指向存在的 `id`；`[edge_attachment]` → 说明 SVG 被手工改坏，重新渲染。
- **图例不一致**：`[legend_consistency]` → 每条用到的 `kind` 都要有图例项，且样式/颜色一致；多余图例项也要删。
- **重叠**：`[node_overlap]` → 调整坐标或减小节点。
- **PDF 文字丢失**：`[pdf_text]` → 若含中文，确认环境有 CJK 字体（脚本会自动注册 Noto/Droid 回退字体并用 Type42 嵌入）；纯英文用 DejaVu Sans。

## 异常处理（诚实报告，不伪造）

- 材料缺失/无法判断：`result.json.status=partial`，在 `uncertainty` 写明缺什么、为什么无法判断；**不要编造数值或补造来源**。
- 描述矛盾（如材料说抑制但图例标激活）：以材料正文为准，矛盾点写入 `uncertainty`，不要悄悄改方向。
- 字体缺失/导出失败：读 `verify` 的报错，换字体或降级为纯 SVG 交付，并在 `uncertainty` 注明 PDF 限制。

## 最小调用示例

见 `examples/pathway_spec.json`（一个受体信号级联示例，**仅示意接口，不冒充正式案例答案**）。运行：

```bash
python3 SCHEMATIC render --spec examples/pathway_spec.json --out /app/work/example --name example
python3 SCHEMATIC verify --spec examples/pathway_spec.json \
  --svg /app/work/example/example.svg --pdf /app/work/example/example.pdf
```

## 边界与限制

- 版面自动布局是确定性的分层/环形算法，复杂交叉结构建议显式坐标。
- 文字宽度用字形启发式估计（CJK≈1.0 em、ASCII≈0.62 em），用于节点自适应与溢出检查；极端字体下以 `verify` 报告为准。
- PDF 的 CJK 渲染依赖运行时环境的 CJK 字体（脚本自动探测 Noto/Droid）；若环境无 CJK 字体，SVG 仍正确、PDF 文字会缺失并如实报出。
- 不负责数值统计计算；图表若含数据映射，由 Agent 把映射关系写进 spec 的 meta 并在 `result.json.sources` 中逐项说明。
