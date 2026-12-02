# 实测记录（装置图与技术路线图）

2026-12-02 本机实测。数字取自各次运行的 `result.json` / `checks/checks.json` / `checks/validation.json`。

## 主链路

| 用例 | 规模 | status | checks | 画布 |
|---|---|---|---|---|
| 连续流光催化装置 | 11 个单元 / 10 条管路 / 4 种介质 | success | warn（1 条提示补引文） | 180 × 193.7 mm |
| 四阶段技术路线 | 4 个阶段 / 3 条依赖 | success | pass | 180 × 110 mm |

装置用例覆盖：储液瓶→蠕动泵→混合器→光反应器→冷阱→紫外检测器→馏分收集器的主链，
氮气瓶与 LED 作为辅助部件挂在各自服务的单元下方，检测器经信号线接计算机，反应器顶部接尾气出口。
介质分为液体（实线）、气体（虚线）、光路（点划线）、信号（点线），线型互不相同。

## 异常路径（故意做错）

| 注入的错误 | 系统响应 | 级别 |
|---|---|---|
| 管路端点写成不存在的单元 | `apparatus.connection_endpoints` fail | fail |
| 管路接到单元未声明的接口 | `apparatus.port_declared` fail | fail |
| 两条液体管路占用同一个 `in` 接口 | `apparatus.port_single_use` fail | fail |
| 单元连到自己 | `apparatus.no_self_loop` fail | fail |
| 管路证据句两个端点都未点名 | `apparatus.pipe_traceable` fail | fail |
| 证据句只点到一端 | `apparatus.pipe_naming` warn | warn |
| 某单元无任何管路 | `apparatus.connectivity` warn | warn |
| 阶段依赖指向后序阶段 / 成环 | `route.dependency_order` / `route.acyclic` fail | fail |
| 阶段输入由更晚的阶段产出 | `route.input_available` fail | fail |
| 阶段缺目标或缺产出 | `route.stage_complete` warn | warn |
| 步骤号跳号或重复 | `steps.contiguous` / `steps.unique` fail | fail |

> 说明：端口占用规则区分介质——液体、气体、固体占用接口（不可共用），
> 光束与信号线可穿过同一侧壁，除非接口显式标 `"multi": true`。

## 未覆盖

1. 平台 3 个固定案例未在本地运行，本文不声称任何平台分数。
2. 无法自动判断"管路上是否缺一个阀/泵"这类领域正确性，只能保证图上有的管路可溯源、接口自洽。
3. 装置图布局为单行/蛇形链式，未做管线交叉的全局最小化；元件多于 12 个时可能交叉增多。
4. 未实现局部放大视图（inset）。
5. 步骤号与正文顺序的比对依赖人工给定的 `step` 字段，未从正文自动抽序号。
