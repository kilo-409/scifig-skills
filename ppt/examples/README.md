# 示例：论文 → 学术 PPT（EXAMPLE ONLY）

演示完整链路「材料 → 主线 → 页级主张 → 可编辑 deck → 渲染验证」，不是任何正式案例的答案。

## 输入
```
deck_case/
├── case.json      # 案例约束：受众、页数
├── deck.json      # 唯一真源：每页的 title / claim / bullets / figure / source / notes
└── materials/     # paper.md + figure1.png（插图由 make_example_figure.py 生成）
```

## 调用
```bash
python3 examples/make_example_figure.py     # 生成示例插图（仓库保持纯文本）
python3 scripts/build_deck.py --input examples/deck_case --out /tmp/deck \
        --spec examples/deck_case/deck.json
```

## 实际输出（运行时生成，`example_output/` 只放文本记录）
| 文件 | 说明 |
|---|---|
| `deck.pptx` | 8 页：封面 + 6 内容页 + 结论；标题与正文是占位符文本，图为嵌入媒体，备注在 notesSlide |
| `preview/deck.pdf` | LibreOffice 渲染，8 页；`pdftotext` 可读回每页标题 |
| `preview/slide-1.png` | 首页预览 |
| `checks/checks.json` | 13 项检查 |
| `result.json` | status / artifacts / sources / uncertainty |

实测：`status=success`，`checks.overall=warn`（3 页备注偏短），页数 8/8，
数字全部可在材料中找到，引用图存在且被等比缩放嵌入。
