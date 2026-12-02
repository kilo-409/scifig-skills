# source-value-chart — 科研数据图表生成与编辑 Skill

把源表变成可编辑、可复核、可直接投稿的图表：**每个柱、点、热图单元都记住它来自哪一行哪一列**，
导出后再从 SVG 反读一遍，数值对不上就不算完成。

针对的失败形态：图很漂亮但柱子数字对不上表、图例与系列错配、轴单位量级写错、
分类名拼错、中文标注变方框、多面板错位、导出只有位图或文字被转曲、改一个标签要重画。

## 目录

```
SKILL.md                       # 供 Agent 加载的指令
scripts/
  run_chart.py                 # 主入口：摄取 → 映射 → 出图 → 反读 → 检查 → result.json
  edit_chart.py                # 改映射并重导全格式（带 change_log）
  chartlib.py                  # 引擎：数据加载、六类图型、图元注册、SVG 反读
  chartchecks.py               # 17 项检查：图例/单位/量程/误差线/空值/重叠/导出
  pdf_tables.py                # 从 PDF 文本层取表（不猜数）
references/
  chart_spec.md                # spec 字段全表
  checks_and_styles.md         # 检查项、导出预设、反读原理与边界
examples/
  example_case/                # 最小可运行示例（EXAMPLE ONLY）
  example_output/              # 该示例的实际输出
```

## 依赖

| 组件 | 版本 | 用途 | 缺失时 |
|---|---|---|---|
| Python | ≥3.9（实测 3.12.4） | 运行时 | 必需 |
| matplotlib | ≥3.6（实测 3.10.9） | 渲染、PDF/PNG/EPS | 必需 |
| pandas / numpy | ≥1.5 / ≥1.24（3.2.1 实测 2.3.1 / 2.3.2） | 取表与数值 | 必需 |
| Pillow | ≥9（实测 12.2.0） | TIFF、dpi/色彩校验 | 必需 |
| openpyxl | ≥3（实测 3.1.5） | 读 xlsx | xlsx 不可读 |
| fontTools | ≥4（实测 4.62.1） | 从 .ttc 抽 CJK 字面 | 中文可能出日文字形 |
| poppler-utils | `pdftotext`/`pdffonts`/`pdfinfo` | 取表、PDF 文字回读 | 相关检查记 warn |

```bash
pip install matplotlib pandas numpy pillow openpyxl fonttools
apt-get install -y poppler-utils fonts-noto-cjk
```

不依赖网络与个人文件。

## 快速开始

```bash
python3 scripts/run_chart.py --input /input --out /app/output           # 1. 摄取，出模板
python3 scripts/run_chart.py --input /input --out /app/output \
        --spec /app/output/source/chart_spec.json                        # 2. 出图 + 反读校验
python3 scripts/edit_chart.py --spec /app/output/source/chart_spec.json \
        --set 'chart.y.labels=["Control","LPS 24 h"]' \
        --out /app/output --input /input                                 # 3. 改映射，重导
```

示例（无需 /input）：

```bash
python3 scripts/run_chart.py --input examples/example_case --out /tmp/ex \
        --spec examples/example_case/spec.json --formats svg,pdf,png,tiff
```

## 方法要点

1. **只写列名，不写数字**。spec 里 `y.columns` / `error.columns` / `pivot` 全部指向表字段；
   数值来自文件，改数据即改图。
2. **图元注册**。绘制时每个 mark 得到稳定 id `mark-m1_s0_p3`，登记源行号、列名、误差、语义。
3. **反读校验**。导出 SVG（72 dpi，1 单位 = 1 pt）后解析 `<g id="mark-...">`，用面板记录的坐标变换反解：
   柱取上边缘、点取中心、热图取色阶位置；与源值比对，容差 0.2%（热图 1%）。
   轴范围写错、对数设置错、柱被截断到轴外，都会在这里暴露。
4. **检查分层**。图例↔系列、单位↔表头、量程↔数据、误差线语义与 n、空值、分类名是否见于材料、刻度重叠、SVG/PDF/PNG 合规。
5. **改图成本低**。`edit_chart.py` 打补丁、记 before/after、自增 revision，重导并重跑反读。

## 与现成绘图工具的边界

- 不做统计方法选择、不做显著性计算：`significance` 只负责把给定的括号与标记画上去。
- 与"通用图表库 + 手写脚本"的分界：映射与样式是数据，不是代码；每张图自带图元—数据对照表与反读结果。
- 与"AI 直接生成图片"的分界：没有像素级生成，所有图元由数据与 spec 决定，可 diff、可回滚。

## 已知限制

- 图型：bar / grouped / stacked / line / scatter / box / heatmap 与多面板；未实现双 y 轴、误差带、森林图、气泡图。
- 箱线图校验的是五数概括的重算结果，不做几何反读（箱体几何随样式变化大）。
- 热图反读依赖色阶量化，容差 1%；色阶被裁到很窄区间时精度下降。
- 布局为规则式（面板网格 + 固定边距），超长分类标签需 `x.rotate` 或缩短，不做自动缩写。
- 字体若目标机缺失，中文退回 DejaVu 并在 `limits` 写明，不静默替换。
- 未实现 PPTX 导出（`python-pptx` 非默认依赖）；汇报场景导出 PNG/SVG 后由用户插入。

## 维护

- 版本 1.0.0；`result.json.generated_by` 记录 Python 与 matplotlib 版本。
- 新增图型：在 `chartlib.draw()` 加分支并登记 marks；`chartchecks` 自动覆盖通用检查。
- 新增检查：在 `chartchecks.py` 加函数返回 `{check,status,detail,severity}`，`overall()` 汇总。
- 回归：`examples/example_case` 跑通且 `roundtrip` 为 `6/6`、`overall=pass` 即视为未破坏主链路。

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
