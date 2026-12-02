---
name: academic-deck-edit
description: "Generate and EDit academic decks: read a starting .pptx, apply instruction-driven edits (compress / expand / change audience / rename-safe replace / insert figure / rewrite notes), keep the master and layouts byte-identical, log every revision with before/after text, and revert to any revision. Also builds decks from a paper: one claim per slide, a source locator and speaker notes on every slide, real template-built PPTX (master + layouts + placeholders), preview rendered through LibreOffice, and checks for slide count, text overflow, font floor, traceable numbers and dangling figure references. Use for 论文转PPT, 学术汇报, 组会汇报, 答辩 PPT, conference talk slides, paper to slides."
---

# 论文转学术 PPT（paper-to-academic-deck）

把连续叙述的论文重写成**页级离散表达**：一页一个主张，主张背后挂着论文里的具体位置，
打开就能放映，讲稿在备注里，而不是把摘要按顺序贴进文本框。

## 何时使用

- 给定论文/研究材料，要求生成汇报用 PPT（组会、答辩、会议、基金答辩）；
- 给定一份已有 deck，要求在模板内改写或补页；
- 要求交付可编辑 `.pptx` + 预览件 + 每页来源定位。

不适用：论文精读结论的生成、图表本身的美化设计、文字润色。

## 运行环境

输入 `/input`（`case.json`、`task.md`、`materials/`、可选的 `.png/.jpg` 图），输出 `/app/output`。

| 组件 | 用途 | 缺失时 |
|---|---|---|
| Python ≥3.9 | 运行时 | 必需 |
| matplotlib / Pillow | 生成与缩放插图 | 插图按原尺寸嵌入 |
| LibreOffice（`soffice`） | 把 pptx 渲染成 PDF/PNG 以证明能打开 | `deck.opens_and_renders` 记 warn，不谎报通过 |
| poppler（`pdftoppm`/`pdfinfo`/`pdftotext`） | 预览截页、页数、文字回读 | 同上 |

**不需要 python-pptx**：`scripts/scifig_pptx.py` 直接写 OOXML（主题 + 母版 + 两个版式 + 每页 slide + 备注页 + 媒体），
所以任何沙箱都能产出真正的 `.pptx`。装了 python-pptx 也不冲突。

## 编辑既有 deck（本题重点）

如果案例给了起始 deck（`/input/start.pptx`），不要在它上面手工改 XML，也不要整份重写——
先把它读成 spec，再按指令改 spec，最后按母版重建。

```bash
# 1. 读起始 deck（图片会被抽出来重新嵌入，不丢图）
python3 scripts/edit_deck.py --input /input --out /app/output --pptx /input/start.pptx

# 2. 按指令编辑（可多次叠加，每次一个 revision）
python3 scripts/edit_deck.py --input /input --out /app/output \
  --spec /app/output/source/deck.json \
  --op 'compress:slide=3;to=2;chars=28' \
  --op 'audience:slide=3;as=advisor' \
  --op 'replace:text=Cu–N4=>CuN4' \
  --op 'figure:slide=5;path=materials/fig2.png;caption=循环稳定性;label=图 3' \
  --op 'notes:slide=7;text=这一页主动讲局限……'

# 3. 看改了什么，或回到某一版
python3 scripts/edit_deck.py --input /input --out /app/output --list
python3 scripts/edit_deck.py --input /input --out /app/output --revert 2
```

支持的操作：

| op | 参数 | 作用 |
|---|---|---|
| `compress` | `slide=`, `to=`, `chars=` | 压到指定要点数与每点字数上限，只截断不加词 |
| `expand` | `slide=`, `with=` | 追加一条要点（内容须来自材料） |
| `audience` | `slide=`, `as=advisor/reviewer/peer` | 换受众改写主张句的落点 |
| `replace` | `text=旧=>新` | 全文替换，并检查是否改坏了规范术语 |
| `set` | `slide=`, `field=`, `value=` | 直接改某页某字段 |
| `figure` | `slide=`, `path=`, `caption=`, `label=` | 换图/补图，带图注与编号 |
| `notes` | `slide=`, `text=` | 重写讲稿 |
| `revert` | `--revert N` | 回到第 N 版（快照恢复） |

**编辑相关校验**

| 检查 | 含义 | 级别 |
|---|---|---|
| `edit.template_preserved` | 主题/母版/版式在编辑前后字节一致 | fail |
| `edit.log_present` | 每次改动都有 revision 与 before/after | warn |
| `edit.no_noop_op` | 没有"改了但什么都没变"的空操作 | warn |
| `edit.terminology_kept` | `terms` 里的规范术语未被改写（Cu–N4 不能变 CuN4） | warn |
| `edit.figure_numbering` | 图号沿页序递增且不重复（图 2 → 图 3 合法） | fail |
| `edit.notes_follow_text` | 改了文字的页，讲稿也更新 | warn |

改一页不会动母版：每次重建都从同一份 theme/master/layout 生成，并且校验哈希未变。

## 工作流

### 1. 读材料，抽主线

```bash
python3 scripts/build_deck.py --input /input --out /app/output
```

没有 `deck.json` 时会输出模板与素材清单（`source/deck.template.json`），先看清单再动笔。

主线四问：**问题是什么 → 怎么做 → 证据是什么 → 边界在哪**。一页只回答一问的一部分，
标题写主张而不是主题词（"Cu–N4 位点被两种独立手段确认"，不是"结构表征"）。

### 2. 写 deck.json

```json
{"slide_count": 8, "template": {"accent": "0072B2"},
 "slides": [
  {"kind": "title", "title": "…", "subtitle": "组会汇报", "notes": "开场 30 秒说什么"},
  {"kind": "content", "title": "降解性能",
   "claim": "60 min 内 20 mg/L 四环素降解 98%",
   "bullets": [{"text": "可见光 λ > 420 nm"}, {"text": "对照低于 10%"}],
   "figure": "materials/figure1.png", "figure_label": "图 2", "caption": "降解动力学",
   "source": "p1 第 4 段；图 2", "body_pt": 1800,
   "notes": "讲这张图时先说什么、留什么余地、可能被问什么"}]}
```

硬规则：

- 每页 `claim` 必填——它是这一页的结论，不是标题的重复；
- 每页 `source` 必填，写页码/图号/表号，让人能翻回原文；
- `notes` 写讲解动线（先说什么、哪里留余地、可能被问什么），**不要复述 bullet**；
- `figure` 只放真实存在的文件；论文里没有的图不许"示意"出来；
- 数字只从材料里搬，不换算、不改单位。

### 3. 出件与自检

```bash
python3 scripts/build_deck.py --input /input --out /app/output --spec /app/output/source/deck.json
```

产物：`deck.pptx`、`preview/deck.pdf`、`preview/slide-1.png`、`checks/checks.json`、`result.json`。

| 检查 | 含义 | 级别 |
|---|---|---|
| `deck.slide_count` | 与约定页数一致（±1） | warn |
| `deck.one_claim_per_slide` | 每页有主张句 | warn |
| `deck.source_locator` | 每页有来源定位 | fail |
| `deck.numbers_traceable` | 页面上每个数字都能在材料里找到 | fail |
| `deck.figures_resolve` | 引用的图文件都存在 | fail |
| `deck.notes_present` | 每页备注 ≥40 汉字 | warn |
| `deck.notes_add_value` | 备注不是 bullet 的复读 | warn |
| `deck.text_fits` | 正文按字号估算不溢出文本框 | warn |
| `deck.font_floor` | 正文 ≥16 pt（投影可读） | warn |
| `pptx.package_parts` | 含母版/版式/主题等必要部件 | fail |
| `pptx.slides_match_spec` | slide 部件数与页数一致 | fail |
| `deck.opens_and_renders` | LibreOffice 能打开并渲染出同样页数 | fail |
| `deck.text_recoverable` | 渲染 PDF 后标题仍可回读 | warn |

### 4. 改稿

改 `deck.json` 的对应页后重跑；`source/deck.json` 始终是唯一真源。
单页改文字不要重写整份 spec。

## 模板

`template.accent` 控制主色（写入主题 accent1 与母版顶条）。母版提供顶条与页脚线，
版式 1 为封面（标题 + 副标题占位符），版式 2 为内容页（标题 + 正文占位符）。
需要单位模板时，把单位模板的 `slideMaster`/`slideLayout` 部件替换进 `ppt/` 并保持关系文件一致。

## 异常处理

| 情况 | 处理 |
|---|---|
| 材料里找不到 `deck.json` | 输出模板 + 素材清单，返回 `partial`，不硬编 |
| 页面数字在材料中不存在 | `deck.numbers_traceable` fail，指出具体数字 |
| 引用的图不存在 | `deck.figures_resolve` fail，不静默跳过 |
| 文字溢出 | `deck.text_fits` warn，建议拆页或删词 |
| 缺 LibreOffice | 只做 OOXML 部件检查，`deck.opens_and_renders` 记 warn |
| 缺字体 | 主题声明 Source Han Sans SC，预览可见替换效果，不声称已嵌入 |

## 交付物

```
/app/output/
├── deck.pptx                 # 可编辑：标题/正文是占位符文本，图为嵌入媒体，备注在 notesSlide
├── preview/deck.pdf|slide-1.png
├── checks/checks.json
├── source/deck.json          # 唯一真源
├── assets/                   # 嵌入用图（等比缩放）
└── result.json
```

## 自查三问

1. 随便挑一页，能否指出它的主张、它引用的原文位置、以及讲这页时要说的话？
2. 把 `deck.pptx` 用 PowerPoint 打开，标题能不能直接双击改字、图能不能换？
3. 把页面上的数字逐个回原文核对，有没有一个是搬运时被改写的？
