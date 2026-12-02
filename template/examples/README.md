# 示例：把内容套进单位模板（EXAMPLE ONLY）

```bash
python3 scripts/make_demo_template.py        # 生成 4:3 墨绿单位模板（三个版式）
python3 examples/make_example_figure.py      # 生成示例插图
python3 scripts/conform_deck.py --input examples/unit_case --out /tmp/deck \
        --template scripts/unit_deck_template.pptx
```

模板特征（用来验证继承是否真的发生）：4:3 画布、accent1 = `1F5C3A`、标题 Times New Roman + SimHei、
正文 SimSun、母版底部墨绿色带、三个版式（封面 / 标题和内容 / 仅标题）。

实测：9 页，主题/母版/版式哈希与模板一致，内容页正文落在 `<p:ph idx="1"/>`，
LibreOffice 导出 9 页并回读 9/9 标题；模板字体 Times New Roman 本机缺失，被渲染器替换为
Liberation Serif，`exp.fonts_reported` 如实记录。

`example_output/` 只放文本：`checks.json` 与 `result.json`。
