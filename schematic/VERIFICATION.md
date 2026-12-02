# 验证记录（正例 + 反例实测）

本文件记录 `schematic.py` 各能力与检查的**实际运行结果**：每条检查都配了正例（应通过）与
反例（故意做错，应报错），反例证明"元素裁切 / 文字溢出 / 连线悬空"确实会被检查抓到。
所有数字来自本次工作区真实运行，未杜撰。

## 运行环境

- Python 3.12.4，numpy 2.3.2，matplotlib 3.10.9
- `pdftotext`（poppler）用于 PDF 文字抽取
- CJK 字体：Noto Sans CJK / Droid Sans Fallback（脚本自动注册，Type 42 嵌入）
- 脚本：`submission/schematic.py`；示例 spec：`submission/examples/pathway_spec.json`

## 1. 正例：spec → SVG/PDF/PNG → 往返一致 → 全部检查通过

命令：

```bash
python3 schematic.py render --spec examples/pathway_spec.json --out out/ --name pathway_spec
python3 schematic.py verify --spec examples/pathway_spec.json --svg out/pathway_spec.svg --pdf out/pathway_spec.pdf
python3 schematic.py roundtrip --spec examples/pathway_spec.json --svg out/pathway_spec.svg
```

实测结果：

- `render` → `status: OK`，产出 `pathway_spec.svg`（7699 B）、`pathway_spec.pdf`（21.8 KB）、`pathway_spec.png`。
- `verify` → `status: PASS`，`n_issues: 0`；8 项检查全部通过：
  `clipping`、`text_overflow`、`dangling_edges`、`node_overlap`、`legend_consistency`、
  `group_consistency`、`roundtrip`、`edge_attachment`。
- `pdf_text` → `ok: true`，`n_chars: 959`，`has_text: true`（`pdftotext` 抽取到
  "Receptor-mediated signaling cascade / Ligand / Receptor / Kinase / Transcription factor /
  Target gene / binds / activates / phosphorylates / induces / feedback" 等全部文字）。
- `roundtrip` → `ok: true`，`nodes 5/5`、`edges 5/5`（SVG 解析回的几何与 spec 逐项对齐）。

## 2. 反例：元素裁切被抓到

把示例里节点 `target` 从 `x=130` 改到 `x=168`（`w=30`，右缘 183 mm > 画布 170 mm − 边距 6 mm）：

```bash
python3 schematic.py verify --spec neg_clip.json --svg out/neg_clip.svg --pdf out/neg_clip.pdf
```

实测：`status: FAIL`，退出码 1，报告：

```
[clipping] node 'target' clipped: bbox=(153.00,60.50,183.00,71.50) outside margin 6.00
[pdf_text] node 'target' text 'Target gene'
```

（裁切同时导致 PDF 里该文字被图形裁掉、抽取缺失，两个检查都如实报出。）

## 3. 反例：文字溢出被抓到

把节点 `receptor` 的 `label` 改成 `ExtremelyLongUnwrappableReceptorLabelText` 且 `w=14`：

```bash
python3 schematic.py verify --spec neg_overflow.json --svg out/neg_overflow.svg --pdf out/neg_overflow.pdf
```

实测：`status: FAIL`，退出码 1，报告：

```
[text_overflow] node 'receptor' text overflow: text 67.26mm > inner box 10.00mm
```

（文字宽度用字形启发式估计：CJK≈1.0 em、ASCII≈0.62 em，与节点自适应尺寸同一套度量，因此可复现。）

## 4. 反例：连线悬空被抓到（两层）

**4a. 边引用不存在的节点（schema 层）**：给 spec 增加 `{"id":"e_bad","from":"kinase","to":"ghost"}`：

```bash
python3 schematic.py verify --spec neg_dangling.json ...
```

实测：退出码 1，报错 `ValueError: spec validation failed: edge 'e_bad' to='ghost' references unknown node`。

**4b. SVG 被手工改坏、线端点脱离节点（几何层）**：把示例 SVG 中边 `e1` 的目标端点从
`y2=50.5` 改成 `y2=5`（远离 receptor 节点框 `15..45, 50.5..65.5`）：

```bash
python3 schematic.py verify --spec examples/pathway_spec.json --svg broken_svg.svg --pdf out/pathway_spec.pdf
```

实测：`status: FAIL`，退出码 1，报告：

```
[edge_attachment] edge 'e1' endpoint (30.00, 5.00) detached from node 'receptor' bbox (15.00..45.00, 50.50..65.50)
```

## 5. 正例：编辑（改文字 / 移动 / 换色）不丢元素、不重排

对示例 spec 施加补丁（把 `kinase` 改文字为 `ERK kinase`、上移 8 mm；把 `tf` 换色；
把边 `e2` 注释改为 `phosphorylates`）：

```bash
python3 schematic.py edit --spec examples/pathway_spec.json --patch patch1.json \
  --before out/ --out out_edited/ --name pathway_edited
```

实测 `edit_report`（元素数 15 → 15）：

```
ok: true
lost_elements: []
unexpected_added: []
changed_untouched: []            # 未点名元素逐字节不变 = 不重排
changed_touched: [node:kinase, node:tf, edge:e2, edge:e3, edge:e5]
moved_node_ids: [kinase]
```

说明：`edge:e3`、`edge:e5` 因连接被移动的 `kinase`，其端点坐标随动（保持吸附），
这属于"移动节点"的应有行为；其余所有元素（ligand、receptor、target、e1、e4、图题、四个分组）
签名逐字节不变，证明**没有重排、没有丢失**。

## 6. 正例：增删元素同样保真

补丁 = 删除边 `e5` + 新增节点 `cofactor`（属 `cytoplasm` 组）+ 新增边 `e6`：

实测 `edit_report`（元素数 15 → 16）：

```
ok: true, lost_elements: [], unexpected_added: [], changed_untouched: []
```

新增节点自动并入其 `group` 声明的分组（cytoplasm 组边界随之扩展），删除节点也会从分组移除。

## 7. 正例：中文标签 PDF 文字可提取

中文 spec（节点 `细胞膜受体` → `信号通路`，边注释 `激活`，图题 `示意图：信号转导`）：

```bash
python3 schematic.py render --spec cjk.json --out out/ --name cjk
python3 schematic.py verify --spec cjk.json --svg out/cjk.svg --pdf out/cjk.pdf
```

实测：`status: PASS`，`pdftotext` 抽取到 `示意图：信号转导 / 细胞膜受体 / 激活 / 信号通路`，
`pdf_text.ok: true`（脚本自动注册 CJK 字体并以 Type 42 嵌入；若不设 Type 42，抽取结果为空
`\x00\x02`，这正是本检查存在的意义）。

## 8. 正例：无坐标自动布局

spec 只给实体与关系、不给 `x/y`（含环 E→C）：`layout` 输出确定性的环形布局，
`verify` → `status: PASS`（`n_issues: 0`）。

## 结论

- 判据"spec 驱动 / SVG 往返一致 / PDF 文字可提取 / 编辑不丢不重排"均有正例实测通过；
- 判据"反例证明裁切/溢出/悬空被检查抓到"有 §2、§3、§4 三个反例实测，均退出码 1 并给出定位信息。
