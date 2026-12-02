# 检查项与导出预设

## 检查清单（checks.json）

| check | 通过标准 | 失败/告警含义 |
|---|---|---|
| `marks.roundtrip` | 全部图元从 SVG 反读，相对误差 ≤0.2%（热图 1%） | 图元数值与源数据不符，或轴范围/对数/裁剪出错 |
| `marks.unmatched` | 无需告警 | 某些图元未能反读（几何解析失败/被裁剪），逐个列出 mark_id |
| `legend.series_alignment` | 图例项 == 绘制系列标签且顺序一致 | 图例与系列错配（最高频硬伤） |
| `legend.duplicate_columns` | 无重复数值列 | 同一列被画两次 |
| `axis.unit_in_label` | 单位出现在轴标题里 | 轴上无量纲说明 |
| `axis.unit_matches_header` | 表头量纲与 `y.unit` 一致 | 单位写错或漏（如 表头 μM，轴写 mM） |
| `axis.log_scale` | 对数轴下限 > 0 | 对数轴含非正值，图会崩 |
| `axis.range_covers_data` | 数据落在轴范围内 | 数据被截断 |
| `axis.bar_baseline` | 柱图基线为 0（或数据本身有负值） | 柱图从非零开始，夸大差异 |
| `errorbars.present` | 声明了误差列就有误差棒 | 声明了却没画 |
| `errorbars.semantics` | sd/sem/ci95/range 之一 | 误差线含义不明 |
| `errorbars.sample_size` | 声明 n | 无法判断误差线可解释性 |
| `data.missing_values` | 无空单元 | 有空值，相应图元未画（已记 issues） |
| `label.entity_in_materials` | 分类名能在材料原文中找到 | 疑似拼写错误/自造分组名 |
| `annotations.tick_overlap` | 刻度标签互不重叠 | 长标签挤在一起，需旋转或缩写 |
| `svg.text_is_text` | 存在 `<text>` | 文字被转曲，无法再编辑 |
| `svg.mark_ids` | 每个图元有 `mark-*` 组 | 图元不可定位，无法回溯数据 |
| `svg.no_outlined_text` | 无 `<font>` 定义 | 字体被转曲 |
| `pdf.text_recoverable` | 轴标题/刻度/图例可从 PDF 文本层读回 | 字体未嵌入或文字被转曲 |
| `pdf.fonts_embedded` | 全部 `emb=yes` | 投稿系统换机后字体丢失 |
| `png.dpi` / `png.mode` / `png.pixels` | 600 dpi / RGB / 像素与 mm 匹配 | 分辨率或色彩空间不合规 |

`overall`：任一 fail → fail；仅 warn → warn；否则 pass。`status`：有 fail 或渲染错误 → `partial`；无 SVG → `failed`。

## 导出预设

| 场景 | 尺寸 | 格式 | dpi |
|---|---|---|---|
| 单栏 | 85–89 mm 宽 | SVG + PDF + TIFF | 600 |
| 双栏 | 180 mm 宽 | SVG + PDF + TIFF | 600 |
| 汇报 | 160×100 mm | SVG + PNG | 300–600 |

`run_chart.py --formats svg,pdf,png,tiff --dpi 600`。SVG 以 72 dpi 导出，坐标单位即 point，便于反读与在 Illustrator 中精确对齐。

## 反读校验的原理与边界

1. 绘制时记录每面板的坐标变换 `(sx, ox, sy, oy)` 与画布高度 `H`；
2. 导出 SVG（viewBox 单位 = point）；
3. 解析每个 `<g id="mark-...">` 的首个路径/圆/用，取包围盒；
4. 柱取上边缘（负值取下边缘），点取中心，热图取填充色在色阶上的位置；
5. `value = (H - y_svg - oy) / sy`（对数轴取 `10^value`）。

因此该检查验证的是**导出件里确实编码了源数值**：轴范围错误、对数设置错误、柱被裁剪、导出缩放都会被抓到。它不判断数据本身是否该这样画（统计方法不在本 Skill 范围）。

热图因色阶量化（2048 级）容差放宽到 1%；箱线图校验的是五数概括（由源数据重算并与绘制所用值比对），不做几何反读。
