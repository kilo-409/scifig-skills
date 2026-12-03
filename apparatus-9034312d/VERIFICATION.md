# 验证记录（实验装置与技术路线图 · 正例 + 反例实测）

本文件记录 `apparatus.py` 各能力的**实际运行结果**：每条检查配正例（应通过）与反例
（故意做错，应报错），反例证明"端口未接 / 回路非法 / 介质类型不匹配"会被检查抓到。
数字均来自本次工作区真实运行。

## 运行环境

- Python 3.12.4，numpy，matplotlib（`pdf.fonttype=42` 嵌入，自动注册 Noto/Droid CJK 字体）
- `pdftotext`（poppler）做 PDF 文字抽取
- 脚本 `submission-apparatus/apparatus.py`；示例 `examples/apparatus_spec.json`

## 1. 正例：连续进料反应装置 + 三步分析路线

spec 含 7 个部件（feed tank / pump / reactor / separator / heater / gas collector / product tank）、
6 条端口到端口管路（liquid×4、heat×1、gas×1）、3 个阶段（sample collection → extraction → analysis，
`is_source`/`is_sink`）、2 条 route_edges。

```bash
python3 apparatus.py render --spec examples/apparatus_spec.json --out out/ --name apparatus_spec
python3 apparatus.py verify --spec examples/apparatus_spec.json --svg out/apparatus_spec.svg --pdf out/apparatus_spec.pdf
python3 apparatus.py roundtrip --spec examples/apparatus_spec.json --svg out/apparatus_spec.svg
```

实测：

- `verify` → `status: PASS`，`n_issues: 0`；10 项检查全过（port_reference / port_unconnected /
  port_occupancy / medium_consistency / dag_cycle / dag_ends / dag_completeness / clipping /
  text_overflow / node_overlap）+ roundtrip + pdf_text。
- `roundtrip` → `ok: true`，components 7/7、connections 6/6、stages 3/3、route_edges 2/2。
- `pdf_text` → `ok: true`，`n_chars: 800`，`has_text: true`（pdftotext 抽到 Feed tank/Pump/Reactor/
  Separator/Heater/Gas collector/Product tank/Sample collection/Extraction/Analysis 等全部文字）。
- 中文同样可抽：`pdftotext` 抽到 `实验装置与路线 / 反应釜 / 液体 / 储罐 / 采样 / 分析`。

## 2. 反例：端口未接被抓到

给 `pump` 增加一个非 optional 的 `vent` 端口（`direction:out, medium:gas`）但不接任何 connection：

实测 `verify` → `status: FAIL`，退出码 1：

```
[port_unconnected] component 'pump' port 'vent' is unconnected
```

（给该端口加 `"optional":true` 或在材料中有对应排空管路即可修复。）

## 3. 反例：回路非法被抓到

给 route_edges 增加 `s3 → s1`，使 `s1 → s2 → s3 → s1` 成环：

实测 `verify` → `status: FAIL`，退出码 1：

```
[dag_cycle] route_edges contain a cycle (illegal loop): s3 -> s1 -> s2 -> s3
[dag_ends] technical route has no start stage ...
[dag_ends] technical route has no end stage ...
```

（成环同时使起终点消失，两条 `dag_ends` 报警也正确跟随。）

## 4. 反例：介质类型不匹配被抓到

把 `c1`（tank.out → pump.in）的 `medium` 从 `liquid` 改为 `gas`，而两个端口的 `medium` 仍为 `liquid`：

实测 `verify` → `status: FAIL`，退出码 1：

```
[medium_consistency] connection 'c1' medium 'gas' mismatches port 'tank.out' medium 'liquid'
[medium_consistency] connection 'c1' medium 'gas' mismatches port 'pump.in' medium 'liquid'
```

## 5. 反例（附加）：重复占用与悬空引用

- **重复占用**：新增 `c7: tank.out → reactor.in`（两端口均已被占用）→
  `[port_occupancy] port 'tank.out' is occupied by 2 connections (double occupancy)`、
  `[port_occupancy] port 'reactor.in' is occupied by 2 connections (double occupancy)`。
- **悬空引用**：新增 `c8: pump.out → reactor.nonexistent` →
  `[port_reference] connection 'c8' to='reactor.nonexistent' references a non-existent port`。

## 6. 正例：编辑（改文字 / 移动 / 换色）不丢元素、不重排

补丁：`reactor` 改文字 `Jacketed reactor`、`heater` 下移 2 mm、`separator` 换色：

实测 `edit_report`（元素数 19 → 19）：

```
ok: true
lost_elements: []
changed_untouched: []      # 未点名元素逐字节不变 = 不重排
changed_touched: [component:reactor, component:separator, component:heater, connection:c4]
```

说明：`connection:c4`（heater → reactor.heat_in）因 heater 移动而重新吸附端口，属于"移动部件"的
应有行为；其余所有部件/管路/阶段/路线边签名逐字节不变，证明**不重排、不丢失**。

## 结论

- 判据"端口到端口 / 介质可区分并有图例 / 技术路线合法 DAG"均有正例实测通过；
- 验收要求的三个反例（端口未接 §2、回路非法 §3、介质不匹配 §4）均实测 `status: FAIL` 且退出码 1；
- 附加反例（重复占用、悬空引用）与编辑保真也有实测。
- 不做的领域语义校验（缺阀门/阀门类型/管径压降/正交走线等）已如实写入 SKILL.md 的 limits。
