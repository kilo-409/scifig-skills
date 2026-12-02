# 实测记录（图形摘要）

2026-12-02 本机实测。数字取自 `result.json` / `checks/checks.json` / `checks/validation.json`。

## 主链路

| 用例 | 尺寸 | 面板 | status | checks |
|---|---|---|---|---|
| 单原子催化剂降解抗生素 | 130 × 50 mm（Elsevier 预设） | 4 | success | pass（26 项） |

内容：标题 + 一句话结论 + 四面板（污染 → 催化剂 → 性能 → 机理/稳定性）+ 图例 + 条件脚注。
实测要点：字数 88（预算 100）；最小实质字号 7.0 pt（下限 6 pt）；SVG 面板 id 4/4；
PDF 文本层 5/5 标签可读回；PNG 600 dpi、3070×1181 px；两次渲染 SVG **字节完全一致**。

## 异常路径（故意做错）

| 注入的错误 | 系统响应 | 级别 |
|---|---|---|
| 画布改成 180×120 但仍声明 elsevier 预设 | `ga.canvas_matches_preset` fail → status partial | fail |
| 面板减到 2 个 | `ga.panel_count` warn | warn |
| 删掉一句话结论 | `ga.take_home_message` warn | warn |
| 标签字号降到 5.2 pt | `ga.font_legible` fail → status partial | fail |
| 标签里放 𝕏𝕐（字体无此字形） | `ga.glyphs_available` fail，明确指出字符 | fail |
| 脚注灌入 140 个词 | `ga.text_budget` warn（346 字 vs 100 预算） | warn |

## 上下标处理

`Cu–N₄`、`O₂⁻` 的下标与上标在 Noto Sans CJK 中缺字，渲染前统一展平为 `Cu–N4`、`O2-`，
并把替换记录写进 SVG 元数据与 `ga.scripts_flattened` 检查项——不静默替换，也不让导出件出现豆腐块。

## 未覆盖

1. 平台 3 个固定案例未在本地运行，本文不声称任何平台分数。
2. 配色方案未做色盲模拟；仅校验线型/颜色可区分。
3. 图标库只有 7 种，复杂装置（显微镜、动物、临床流程）需自行用 `device`/`tissue` 近似或扩展。
4. `ga.deterministic` 只比较同一进程内两次渲染；跨环境（不同字体版本）未验证。
5. 面板内自动换行按字宽计算，极长的无空格英文串可能溢出。
