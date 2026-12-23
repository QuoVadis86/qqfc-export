# 项目文档

首次使用从[安装与复现](guides/reproduce.md)开始。继续跑图项目时，先看[进度清单](driving/driving-checklist.md)和[第一阶段观测结果](observation/phase1-observation.md)。补充操作经验写在[车手笔记](driving/driver-notes.md)。

| 目录 | 适合解决的问题 | 文档 |
| --- | --- | --- |
| `guides/` | 如何运行、准备资源和收集影子 | [安装与复现](guides/reproduce.md) · [本地元数据](guides/catalog.md) · [榜单与影子](guides/leaderboard.md) |
| `recordings/` | 从回放能确认哪些信息 | [REP 格式](recordings/replay.md) · [漂移与喷射技巧](recordings/skills.md) · [氮气证据](recordings/nitro.md) |
| `observation/` | 实时能看到什么，怎么记录 | [车况协议](observation/vehicle-state.md) · [JSON 示例](observation/vehicle-state.example.json) · [画面识别](observation/phase1-observation.md) · [触控采集](observation/touch.md) |
| `training/` | 样本如何构建，模型如何验证 | [数据核对](training/training.md) · [输入与动作](training/controls.md) · [过弯预测](training/cornering.md) · [跨图验证](training/generalization.md) |
| `driving/` | 当前阶段和驾驶目标 | [进度清单](driving/driving-checklist.md) · [训练前决策](driving/driving-decisions.md) · [车手笔记](driving/driver-notes.md) |
| `driving/` | 物理机制和闭环实测 | [可行性与阶段](driving/physics-feasibility.md) · [物理接口](driving/physics.md) · [单弯闭环](driving/closed-loop.md) |

[项目首页](../README.md) · [目录规范与提交前检查](../CONTRIBUTING.md#目录规范)
