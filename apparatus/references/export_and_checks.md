# 导出参数与合规检查

## 目标预设

| 场景 | 宽 × 高 | 格式 | 要求 |
|---|---|---|---|
| 单栏图（多数期刊） | 85 mm × 自适应 | SVG + PDF + TIFF/PNG 600 dpi | 字号 ≥ 6 pt，线宽 ≥ 0.25 pt，RGB |
| 双栏 / 通栏 | 180 mm × 自适应 | 同上 | 同上 |
| 投稿附图 | 按 case 约束 | EPS/PDF | 文字可选中，字体嵌入 |
| 网页/答辩 | 1600–2400 px 宽 | PNG | 300 dpi 起 |

`run.py --formats svg,pdf,png,tiff,eps --dpi 600` 控制输出集合；默认 `svg,pdf,png`。

## 为什么同时给 SVG 和 PDF

- **SVG**：`<text>` 保留为文字，分四层（containers/nodes/edges/labels），每个图元带 `id`/`data-ref`/`data-evidence`。改字、换字体、单元素调色都在一分钟内完成。
- **PDF**：matplotlib `pdf.fonttype=42` 写入，字体以 CID/Type42 嵌入；`pdftotext` 能读回全部标签，证明文字未被转成路径。
- **PNG/TIFF**：600 dpi、RGB、LZW 压缩，像素尺寸按 mm 换算，与画布一致。

三者共用同一份 `scene.json` 几何，不存在「SVG 和 PDF 排版不一致」。

## checks.json 条目

| check | 通过标准 | 失败含义 |
|---|---|---|
| `svg.text_is_text` | 存在 `<text>` 且无空文本 | 文字被轮廓化，无法再编辑 |
| `svg.font_declared` | 每个 text 有 `font-family` | 打开后字体回退，字距崩坏 |
| `svg.element_ids` | 每个实体/关系都有 `node-*`/`edge-*` | 图层不可定位，无法脚本化修改 |
| `svg.layers` | ≥ 3 个 layer group | 无法按层编辑 |
| `svg.physical_size` | width 带 mm 且与画布一致 | 插入 Word/LaTeX 后尺寸不对 |
| `svg.no_outlined_text` | 无 `<font>`/glyph 定义 | 字体被转曲 |
| `layout.no_overlap` | 实体框两两不重叠 | 版面重叠，印刷不可读 |
| `pdf.selectable_text` | 全部标签可从 PDF 文本层读回 | 文字被转曲或编码错误 |
| `pdf.fonts_embedded` | `pdffonts` 全部 `emb=yes` | 投稿系统拒收/换机后字体丢失 |
| `pdf.page_size` | 与画布 mm 一致（±0.8 mm） | 缩放错误 |
| `png.dpi` | 与目标 dpi 一致（±1%） | 分辨率不足 |
| `png.mode` | RGB/L | 带 alpha 通道，期刊常拒 |
| `png.pixels` | px ≈ mm/25.4×dpi | 尺寸与标注不符 |
| `style.min_font` | ≥ 6 pt | 缩版后不可读 |
| `style.min_stroke` | ≥ 0.25 pt | 印刷断线 |

`overall`：任一 `fail` → `fail`；仅 `warn` → `warn`；否则 `pass`。
`status` 规则：`overall=fail` 或存在 validation error → `partial`；无 SVG → `failed`。

## 字体

引擎按下列顺序取中文字面：`fc-match :lang=zh-cn` → Noto Sans CJK SC / Source Han Sans SC / Noto Sans SC / WenQuanYi / Droid Sans Fallback / AR PL UMing。
若拿到的是 `.ttc`，用 fontTools 抽出 **SC** 字面存为临时 `.otf`（Noto CJK 的 face 0 是 JP，直接追加会在个别汉字上出现日文字形）。
英文用 DejaVu Sans / Liberation Sans。

无中文字体时：不静默失败——`checks` 记 `cjk_font_missing`，`limits` 写明「中文标签已用兜底字体，需在目标机器安装 Noto Sans CJK SC 后重跑」。

## 常见退回原因与修法

| 症状 | 原因 | 修法 |
|---|---|---|
| PDF 里中文变方块 | 未嵌入 CJK 字体 | 安装 Noto Sans CJK SC 后重跑 |
| TIFF 被系统拒收 | 带 alpha / 无 LZW | 已强制 RGB + LZW；若仍拒，改交 PNG |
| 图中文字与源文不符 | spec 里的 label 被改写 | 改 spec，不要改导出件 |
| 图例多一项/少一项 | 关系类型增删后未重跑 | 重新 `run.py`，图例由实际绘制的类型生成 |
| 数字对不上 | label 里手写了数值 | 改为引用材料原文数字，或用 `notes` 说明来源 |
