# 实测记录（学术 PPT 编辑）

2026-12-02 本机实测。数字取自 `checks/checks.json` 与 `source/history.json`。

## 主链路

| 步骤 | 结果 |
|---|---|
| 生成起始 deck（8 页） | success，13 项检查 warn（3 页备注偏短） |
| 读起始 pptx → 改 3 页 → 重建 | success，revision 3，`edit.*` 6 项全过 |
| `--revert 2` | success，快照恢复，revision 记为一次 revert |
| 母版哈希 | 编辑前后 theme/master/两个 layout 全部一致 |

## 操作实测

| op | 输入 | 结果 |
|---|---|---|
| `compress` | `slide=3;to=2;chars=28` | 3 条要点压到 2 条，只截断不加词，记录 before/after |
| `audience` | `slide=3;as=advisor` | 主张句追加"（供导师快速判断可行性）" |
| `replace` | `Cu–N4=>CuN4` | 命中 3 页；`edit.terminology_kept` warn 指出 Cu–N4 被改名 |
| `figure` | `slide=5;label=图 1` | `edit.figure_numbering` fail：图号变成 [2,1] |
| `figure` | `slide=5;label=图 3` | pass：[2,3] 递增 |
| `notes` | 重写第 7 页讲稿 | `edit.notes_follow_text` pass |

## 实现中修掉的三个问题

1. **读不出正文**：XPath 用错了命名空间（`a:txBody` 应为 `p:txBody`），导致只解析到标题，正文全空、`compress` 成为空操作。修正后按形状名与占位符类型分别取 title/claim/source/caption/body。
2. **副标题被当成要点**：副标题的 `ph idx="1"` 先命中了正文分支。改为先判 `subTitle` 再判索引。
3. **重建后图丢失**：从 pptx 读回的图只留下"这里有一张图"的标记。改为抽出 `ppt/media/*` 到 `assets/inherited/` 再重新嵌入，图才真正随版本走。

## 未覆盖

1. 平台 3 个固定案例未在本地运行，本文不声称任何平台分数。
2. 只解析自建 deck 的形状命名约定（Title/Claim/Body/Caption/Source/Figure）；单位模板若用别的命名，需要先映射。
3. 动画、切换、SmartArt、表格未解析，读入时会被忽略（不报错，但也不保留）。
4. 逐字比对只覆盖 `terms` 列出的术语，未做全文术语一致性。
5. 回退按 revision 快照，未做逐页粒度回退。
