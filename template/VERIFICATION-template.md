# 实测记录（学术 PPT 模板与格式适配）

2026-12-02 本机实测。数字取自 `checks/checks.json`、`result.json` 与输出包内部结构。

## 主链路

示例模板：4:3（25.40×19.05 cm）、主题 accent1 墨绿 `1F5C3A`、标题 Times New Roman + SimHei、
正文 SimSun、三个版式（封面 / 标题和内容 / 仅标题）、母版底部墨绿色带。

| 项 | 结果 |
|---|---|
| 输出画布 | 9144000×6858000 EMU，与模板一致 |
| 主题/母版/三个版式 | sha256 与模板逐部件相同 |
| 页数与版式 | 9 页；封面用版式 1，内容页用版式 2 |
| 占位符 | 内容页标题 `<p:ph type="title"/>`、正文 `<p:ph idx="1"/>`，与版式声明一致 |
| 几何 | 标题框 y=0.90 cm、正文框取自版式、页脚避开底部色带 |
| 导出 | LibreOffice 9 页，`pdftotext` 回读 9/9 标题 |
| 字体 | 导出件实际为 Noto Sans CJK + Liberation Serif；模板字体 Times New Roman 本机缺失被替换，已记 warn |

## 修掉的两个问题

1. **版式关系目标写错**：slide 的 layout Target 写成了 `ppt/slideLayouts/...` 而非相对路径
   `../slideLayouts/...`，`tpl.layout_targets` 立刻报出全部页版式"不在模板中"。
2. **占位符是假的**：日志声称正文写入了 `idx=1`，但 slide XML 里只有标题占位符——
   正文实际是一个普通文本框。这正是题面说的"母版与版式并没有真正继承"。
   修好后把校验也改成**直接读 slide XML 查 `<p:ph idx=...>`**，不再相信日志自述。

## 校验的实测反应

| 注入 | 结果 |
|---|---|
| 用自有母版生成（不套模板） | `tpl.parts_inherited` fail、`tpl.layout_targets` fail |
| 改模板主题字体 | `tpl.theme_fonts` fail |
| 画布改成 16:9 | `tpl.size_match` fail |
| 某页标题框下移 | `fmt.batch_consistency` fail，报出两种坐标 |
| 图被拉伸 | `fmt.image_aspect` fail |
| 正文超出可用高度 | `fmt.text_fits` warn，给出估算与可用版心 |
| 版式无正文占位符 | `tpl.placeholder_fallback` warn 并记录 |

## 未覆盖

1. 平台 3 个固定案例未在本地运行，本文不声称任何平台分数。
2. 只解析单母版、单主题的模板；多母版或 `.potx` 中的额外主题块未处理。
3. 表格、SmartArt、图表对象未解析，模板若以它们承载内容会丢失。
4. 溢出为估算模型（CJK 1 em、拉丁 0.55 em），窄栏混排可能低估。
5. 字体替换只做报告，不做嵌入；跨机器一致性需在装有模板字体的环境复核。
6. 模板自带的图片装饰（母版底图）会保留，但无法判断其与新增内容是否冲突。
