# scifig — 科研示意图生成与编辑 Skill

把一个案例的材料（PDF / 文本 / 数据表）变成**可编辑的科研示意图或图表**，并给出**符合期刊要求的导出件**，
同时留下可独立复核的证据链：每个实体、每条关系、每个数字指向原文的哪一页哪一句。

面向的失败形态：把机制图当配图生成、实体关系画反、图里冒出材料中不存在的基因名与浓度、
图例和配色对不上数据、只给位图改一个字要重画、导出件在字体/分辨率/色彩空间上不合规。

## 目录

```
SKILL.md                       # 供 Agent 加载的指令（触发条件、工作流、异常处理）
scripts/
  run.py                       # 主入口：摄取 → 校验 → 布局 → 导出 → 检查 → result.json
  edit.py                      # 改源文件并重导全格式（带 change_log）
  scifig_ingest.py             # PDF/文本摄取，逐页定位，sha256
  scifig_spec.py               # spec 校验 + 证据回查 + 数字回查
  scifig_layout.py             # 分层布局、A* 正交走线、图面语法
  scifig_core.py               # 场景模型、字体解析（.ttc 抽 SC 字面）、SVG 写出
  scifig_export.py             # 同一场景 → PDF/PNG/EPS/TIFF
  scifig_chart.py              # 数据表驱动的图表（图例由数据列生成）
  scifig_checks.py             # 导出合规与版面检查
references/
  spec_format.md               # figure_spec.json 字段全表
  export_and_checks.md         # 导出预设、检查项、常见退回原因
examples/
  example_case/                # 一个最小可运行示例（示例，不是正式案例答案）
  example_output/              # 该示例的实际输出
```

## 装置图与技术路线

除通用示意图外，本 Skill 支持两类专门输入（`scripts/scifig_route.py`）：

- `components` + `connections`：部件声明端口，管路写 `单元:接口` 与介质（液体/气体/光路/信号/热流/数据/固体/真空），
  校验端点存在、接口已声明、单用接口不被两条物料管路占用、介质线型互不相同、每条管路的证据句点名端点；
- `stages`：阶段写目标、方法、输入、产出、里程碑与依赖，校验依赖只指向前序、输入已由上序产出、依赖无环。

装置默认链式布局（按 `step` 从左到右，辅助部件挂在所服务单元下方），路线默认按阶段顺序排列。

## 依赖

| 组件 | 版本 | 用途 | 缺失时 |
|---|---|---|---|
| Python | ≥ 3.9 | 运行时 | 必需 |
| matplotlib | ≥ 3.6（实测 3.10.9） | 文字度量、PDF/PNG/EPS 导出 | 必需 |
| numpy / pandas | ≥ 1.24 / ≥ 1.5 | 图表数据 | 图表模式需要 |
| Pillow | ≥ 9（实测 12.2） | TIFF/PNG 校验与色彩空间 | 必需 |
| fontTools | ≥ 4（实测 4.62） | 从 .ttc 抽取 SC 字面 | 缺失则退回 ttc 首字面（可能出日文字形） |
| poppler-utils | `pdftotext`/`pdffonts`/`pdfinfo` | PDF 文字回读与字体嵌入检查 | 相关检查记 `warn` |
| 字体 | Noto Sans CJK SC 等 | 中文排版 | 兜底 DejaVu，并写入 `limits` |

```bash
pip install matplotlib numpy pandas pillow fonttools
apt-get install -y poppler-utils fonts-noto-cjk        # 可选但推荐
```

不依赖网络、不依赖任何个人文件；除 `scripts/` 外无隐藏配置。

## 快速开始

```bash
# 1) 摄取：读材料，生成逐页原文与 spec 模板
python3 scripts/run.py --input examples/example_case --out /tmp/demo_out

# 2) 写 spec（参照 references/spec_format.md），或直接用示例
python3 scripts/run.py --input examples/example_case --out /tmp/demo_out \
        --spec examples/example_case/spec.json

# 3) 改一个标签，重导所有格式
python3 scripts/edit.py --spec /tmp/demo_out/source/figure_spec.json \
        --set "entity:E2.label=ARF7（生长素响应因子）" --out /tmp/demo_out \
        --input examples/example_case
```

一次成功运行产出：`figures/*.svg|pdf|png|tif`、`source/figure_spec.json`、`source/scene.json`、
`source/change_log.json`、`evidence/{source_text.md,evidence.csv,numbers.csv}`、
`checks/{validation,checks}.json`、`result.json`。

## 方法要点

1. **实体—关系抽取先于绘图**。图上每个节点/边/分区都要带 `evidence{source,locator,quote}`；
   校验器把引文归一化后在**对应页**做子串匹配，命中才记 `verified`。
2. **关系是有类型的，不是箭头装饰**。六种受控关系（activate/inhibit/sequence/transport/catalyze/bind）各有固定画法；
   包含关系只能用嵌套容器表达，`contains` 作为箭头会被拒绝。
3. **极性反查**。若某条边画成抑制，而它的引文里出现 activat/induc/促进，校验器报警——这是「抑制画成激活」这类错误的直接拦截。
4. **数字溯源**。标签与注释里的数值（含单位）必须能在材料中找到，否则报错；这是「凭空出现浓度/时间点」的拦截。
5. **确定性布局**。拓扑分层 → 重心排序减少交叉 → A* 在候选走廊上正交走线避开实体框 → 同侧多边分槽 → 图例带独立预留带，不压内容。
6. **一份几何，三种导出**。SVG、PDF、PNG/EPS/TIFF 都由同一 `scene` 生成，不会出现「SVG 和 PDF 排版不同」。
7. **改图 = 改 spec**。`edit.py` 打补丁、记录 before/after、自增 revision、重导全格式。
8. **导出前自检**。`pdftotext` 回读验证文字可选、`pdffonts` 验证字体嵌入、DPI/像素/物理尺寸/mm 与 RGB 校验、版面重叠检测。

## 与现成绘图工具的边界

- 不做艺术插画与美化，不做统计方法选择；只负责「结构正确 + 可编辑 + 可导出」。
- 与「生成式配图」的分界：本 Skill 的每个图元都由 spec 决定，可 diff、可回滚、可只改一个标签。
- 与「手绘 SVG 模板」的分界：布局、走线、锚点、图例由数据与关系推导，换一个案例不需要重画模板。

## 已知限制

- 布局是规则式的（分层 + 正交走线），不是全局最优排版；实体很多（> 40）或强循环网络时可能拥挤，需要 `pos` 手动微调。
- 中文引文匹配对 PDF 断行、全半角差异做了归一化，但 OCR 质量差的扫描件仍可能 `quote_not_found`（此时如实标注，不视为通过）。
- 图表模式支持 bar/line/scatter 与误差棒；箱线图、热图未实现。
- 未内置期刊模板库；尺寸/字号/格式以案例约束或 `references/export_and_checks.md` 预设为准。

## 维护

- 版本：`1.0.0`；`result.json.generated_by` 记录 Python 版本与脚本目录。
- 新增关系类型：在 `scifig_layout.py` 的 `REL` 表加一项（画法 + 图例文字），`canon_rel` 的别名表配套。
- 新增检查：在 `scifig_checks.py` 加函数并返回 `{check,status,detail,severity}`，`overall()` 自动汇总。
- 回归：`examples/example_case` 跑通且 `checks.overall` 不为 `fail`，即视为未破坏主链路。

## 打包约束（重要）

平台把本目录当作 **Skill 资源**上传，只接受 **UTF-8 文本**：≤50 个文件、单文件 ≤500KB、合计 ≤2MB、无符号链接。
因此包内**只放** `.md` / `.py` / `.json` / `.csv` / `.svg`；渲染出的 PDF、PNG、TIFF 属于**运行期产物**，
由 `run_*.py` 在执行时写入 `/app/output/figures/`，不随包提交。

打包前自查：

```bash
python3 - <<'PY'
import os
for root,_,fs in os.walk("."):
    for f in fs:
        p=os.path.join(root,f); b=open(p,"rb").read()
        try:
            b.decode("utf-8"); ok = b"\x00" not in b
        except UnicodeDecodeError:
            ok = False
        if not ok: print("BINARY:", p)
PY
```

无输出即合规。（SVG 是文本，可以放；PDF/PNG/TIFF/EPS 都不行。）
