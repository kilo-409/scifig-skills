# 实测记录（论文转学术 PPT）

2026-12-02 本机实测。数字取自 `result.json` / `checks/checks.json` 与 LibreOffice 渲染结果。

## 主链路

| 用例 | 页数 | status | checks | 预览 |
|---|---|---|---|---|
| 单原子催化剂组会汇报 | 8（封面 + 6 内容 + 结论） | success | warn（3 页备注偏短） | LibreOffice 渲染 8/8 页，标题 8/8 可回读 |

内容结构：研究问题 → 设计与结构证据 → 降解性能（含图 2）→ 活性物种 → 稳定性 → 限制与下一步 → 结论。
每页有主张句、来源定位（`p1 第 N 段；图 N`）与讲解备注；页面数字全部可在材料中找到。

## 异常路径（故意做错）

| 注入的错误 | 系统响应 | 级别 |
|---|---|---|
| 页面写材料里没有的数字 | `deck.numbers_traceable` fail，指出具体数字 | fail |
| 某页不写来源 | `deck.source_locator` fail | fail |
| 引用不存在的图文件 | `deck.figures_resolve` fail | fail |
| 备注几乎复读 bullet | `deck.notes_add_value` warn | warn |
| 正文估算超出文本框 | `deck.text_fits` warn，给出页号与估算高度 | warn |
| 正文低于 16 pt | `deck.font_floor` warn | warn |
| 页数与约定差超过 1 | `deck.slide_count` warn | warn |

## 渲染验证

`soffice --headless --convert-to pdf` 成功转换，`pdfinfo` 报告页数与 slide 数一致；
`pdftotext` 能读回每页标题。这一步是"文件真的能打开"的证据，而不是靠自述。

首次实现时插图被放大到 35 cm 并裁掉半张图、正文被图遮住——原因是缩放把 dpi 重复计算了一次。
截图检查发现后改为等比缩放（`w_cm = min(box_w, box_h·w/h)`），并把正文面板高度按字数估算收缩。

## 未覆盖

1. 平台 3 个固定案例未在本地运行，本文不声称任何平台分数。
2. 未适配单位提供的既有模板：替换母版/版式部件的能力在文档中说明，但未做自动匹配。
3. 无法渲染时只用 OOXML 部件检查，不能保证 PowerPoint（相对于 LibreOffice）不提示修复。
4. 文字溢出为估算模型（CJK 按 1 em、拉丁按 0.55 em），极端混排可能误判。
5. 动画、切换、演讲者视图计时未实现。
