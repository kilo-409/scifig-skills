# 示例：15 分钟评审汇报的内容组织（EXAMPLE ONLY）

`plan_case/plan.json` 是一份完整的规划：可检验的目标、听众先验与质疑、9 张主线页（含阶段、主张、
证据强度与理由、逐页秒数）、4 条问答、2 张备用页。

```bash
python3 examples/make_example_figure.py      # 生成示例插图（仓库保持纯文本）
python3 scripts/plan_deck.py --input examples/plan_case --out /tmp/talk \
        --plan examples/plan_case/plan.json
```

实测：12 页、13.8 分钟对应 15 分钟报告、背景占 16%、12 项规划检查与 13 项 deck 检查全部 pass，
输出 `deck.pptx`、`讲稿与问答单.md`、`preview/deck.pdf`。

`example_output/` 只放文本：`checks.json`、`result.json`、`讲稿与问答单.md`。
