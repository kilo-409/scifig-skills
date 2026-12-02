# 运行验证记录（实际执行）

2026-12-02 在本机运行的结果，数字取自各目录的 `result.json` / `checks/checks.json` / `data/svg_verify.json`。
平台在 3 个固定案例上的运行由平台执行，本文不涉及、不预测分数。

## 环境

Python 3.12.4；matplotlib 3.10.9；pandas 2.3.1；numpy 2.3.2；Pillow 12.2.0；openpyxl 3.1.5；fontTools 4.62.1；poppler 24.02.0。
字体：Noto Sans CJK SC（从 `NotoSansCJK-Regular.ttc` 抽第 3 个字面）+ DejaVu Sans。

## 主链路

| # | 图型 | 数据 | 尺寸 | status | checks | 反读 |
|---|---|---|---|---|---|---|
| 1 | grouped_bar + SD 误差棒 | 3 组 × 2 系列 | 89×62 mm | success | pass | 6/6 |
| 2 | line + 误差棒（6 个时间点） | 2 系列 | 89×62 mm | success | pass | 12/12 |
| 3 | heatmap（长表 pivot + colorbar） | 3×4 | 80×55 mm | success | pass | 12/12 |
| 4 | 双面板 a/bar + b/line（各自数据文件） | 6 + 12 图元 | 180×80 mm | success | pass | 18/18 |
| 5 | 示例案例（grouped_bar，交付样例） | 3×2 | 89×62 mm | success | pass | 6/6 |

共同结果：`marks.roundtrip` 最大相对误差 `0.00e+00`（精确反读）；PDF 文本层可读回全部轴标题/刻度/图例；
PNG 600 dpi、RGB、像素与 mm 一致（如 2102×1464 px 对应 89×62 mm）；SVG 保留 `<text>` 与 `mark-*` 组。

## 编辑（源文件而非像素）

```
edit_chart.py --set 'chart.y.labels=["Control","LPS 24 h"]' --set 'chart.style="cell"'
```

| 指标 | 结果 |
|---|---|
| revision | 1 → 2 |
| change_log | `before=["Control","LPS"] / after=["Control","LPS 24 h"]`，样式 `nature → cell` |
| 重导 | SVG/PDF/PNG 全部重生成 |
| 反读 | 仍为 6/6（标签改动不影响数据映射） |

## 异常路径（故意做错）

| 注入的错误 | 系统响应 | 状态 |
|---|---|---|
| `y.labels` 与 `y.columns` 长度不等 | 直接拒绝渲染：`y.labels length must match y.columns` | failed |
| y 轴截断到 [0.5, 1.9]（0.31 的柱不可见） | `marks.roundtrip 4/6`（2 个图元判为 `outside_axis`）+ `axis.range_covers_data` warn | partial |
| y 轴截断到 [0, 1.0]（1.85 与 1.10 的柱被裁） | 同上，`outside_axis` 精确指出 `m1_s1_p0`、`m1_s1_p1` | partial |
| 列名写错 | 报错并列出可用列名 | failed（前一次记录） |
| 空值 | 跳过该图元，写入 `issues` 与 `data.missing_values`，不补零 | — |

> 关于"柱被裁却不影响反读"：matplotlib 的柱路径保留了真实高度，只是被 `clip-path` 裁掉，
> 所以反读仍能得到 1.85；真正暴露问题的是**该值落在轴范围之外**这一判定。这条检查是专门为此加的。

## 反读校验实测精度

| 图型 | 反读机制 | 最大相对误差 |
|---|---|---|
| bar / grouped / stacked | 柱顶（负值取柱底）经坐标逆变换 | 0（浮点级） |
| line / scatter | 标记中心 | 0 |
| heatmap | 填充色在 2048 级色阶上的最近位置 | ≤0.6%（容差 1%） |
| box | 不反读几何，重算五数概括并与绘制值比对 | 0 |

## 未覆盖 / 已知限制

1. **平台 3 个固定案例未在本地运行**（材料不在本地），本文不声称任何平台分数。
2. 双 y 轴、误差带、气泡图、森林图未实现。
3. 热图色阶若被压到极窄区间，颜色反读精度下降（已放宽至 1%，仍可能误判）。
4. 超长分类标签需手动 `x.rotate`；未做自动缩写或分层。
5. 箱线图不校验箱体几何，只校验统计量；箱体被裁剪不会报错。
6. PPTX 未导出（`python-pptx` 非默认依赖），汇报场景以 PNG/SVG 交付。
7. PDF 取表仅处理有文本层的表格；扫描页返回 0 张表并提示，不 OCR。

## 复核方式

```bash
python3 scripts/run_chart.py --input examples/example_case --out /tmp/recheck \
        --spec examples/example_case/spec.json --formats svg,pdf,png,tiff
python3 -c "import json;r=json.load(open('/tmp/recheck/result.json'));print(r['status'], r['export_checks']['overall'], r['primary_result']['marks_matched'], r['primary_result']['marks_total'])"
```

预期输出：`success pass 6 6`。
