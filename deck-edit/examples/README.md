# 示例：读起始 deck → 按指令编辑（EXAMPLE ONLY）

```bash
# 1. 生成起始 deck（也可直接给 /input/start.pptx）
python3 examples/make_example_figure.py
python3 scripts/build_deck.py --input examples/deck_case --out /tmp/base --spec examples/deck_case/deck.json

# 2. 在起始 deck 上编辑：压页、换受众、改图号
python3 scripts/edit_deck.py --input examples/deck_case --out /tmp/edit \
        --pptx /tmp/base/deck.pptx \
        --op 'compress:slide=3;to=2;chars=28' \
        --op 'audience:slide=3;as=advisor'

# 3. 看版本、回退
python3 scripts/edit_deck.py --input examples/deck_case --out /tmp/edit --list
python3 scripts/edit_deck.py --input examples/deck_case --out /tmp/edit --revert 1
```

`example_output/` 只放文本记录（检查结果与 result.json）；pptx 与预览件由运行时生成。
实测：3 次编辑、6 项编辑校验全过、母版哈希不变、图片随版本保留。
