# 弯心 · QQFC Export

一个本地赛道与录像数据浏览器。支持从本机数据表构建赛道和宠物目录，解析已验证的单人 REP 文件，查看车辆轨迹、按键快照和宠物状态。浏览器端不依赖游戏客户端或第三方 CDN。

[文档索引](docs/README.md) · [跑图模型清单](docs/driving/driving-checklist.md) · [当前观测实验](docs/observation/phase1-observation.md) · [目录规范](CONTRIBUTING.md#目录规范)

## 五分钟跑通

安装 Git 和 Python 3.10 或更新版本。在终端执行下列命令，核心流程只用标准库。两份人工样例不含玩家数据，不需要游戏、模拟器或登录。

```shell
git clone https://github.com/QuoVadis86/qqfc-export.git
cd qqfc-export
python -m qqfc.example
python -m qqfc.viewer
python -m qqfc.serve
```

打开[本机上传页](http://127.0.0.1:8741/#upload)，选择 `exports/example-a.rep`，点击「一键解析」。应显示 **81 帧、86 个包、4 条技巧标记、2 次氮气开启**。按 Ctrl+C 结束服务。只想看静态示例时运行 `python -m qqfc.viewer --demo`，双击 `exports/demo.html`。

| 想完成的任务 | 入口 |
| --- | --- |
| 在另一台机器复现、检查结果、交给 AI 继续分析 | [从安装到导出的完整教程](docs/guides/reproduce.md) |
| 读取自己的 REP、了解协议与未确认字段 | [回放数据说明](docs/recordings/replay.md) |
| 采集自己操作的按下、移动和松开 | [蓝叠练习局采集](docs/observation/touch.md) |
| 添加本机赛道、宠物、图标和模型 | [元数据构建](docs/guides/catalog.md) |
| 选择训练特征、排查标签泄漏 | [训练前核对](docs/training/training.md) |
| 将不同采样率的影子转换到统一的 100 ms 决策周期 | [驾驶模型输入与动作](docs/training/controls.md) |
| 查看物理引擎调研结论、阶段与下一项实验 | [物理环境可行性与训练阶段](docs/driving/physics-feasibility.md) |
| 比较蓝叠窗口采集与结构化车况，查看本机取帧测试 | [第一阶段实时感知调研](docs/observation/phase1-observation.md) |
| 查看统一车况、字段单位与实时有效性规则 | [统一车况 v1](docs/observation/vehicle-state.md) · [JSON 示例](docs/observation/vehicle-state.example.json) |
| 补充手游操作、跑法和机制细节 | [车手经验与机制补充](docs/driving/driver-notes.md) |
| 判断何时开始训练、手游实战如何驾驶 | [训练前决策与手游实战验证](docs/driving/driving-decisions.md) |
| 查看驾驶模型进度与验收标准 | [跑图模型补齐清单](docs/driving/driving-checklist.md) |
| 在影子回放中逐项对照高手操作与 AI 预测 | [V2 过弯训练与评估](docs/training/cornering.md) |
| 用两局数据预测下一帧方向并对照误报 | [转向预测实验](docs/training/training.md#下一快照转向预测) |
| 批量整理高手影子、设计跨赛道训练和盲测 | [通用驾驶模型的分阶段计划](docs/training/generalization.md) |

公开库只包含代码、测试与说明。文档的真实样本数据用于解释字段，复现对应数字需要同一份原始文件。合成样例用于验证软件流程。

## 资源与回放

按[元数据构建说明](docs/guides/catalog.md)生成可选资源后，打开[赛车库](http://127.0.0.1:8741/#car)，选择「有模型」，拖动旋转、滚轮缩放、双击复位。部分赛车可切换皮肤。点击「导出 GLB」保存当前静态模型。赛车图标和宠物形态图可直接下载为 WebP。

关于客户端 1.59.0.56365 的 Havok 世界步进、漂移状态、氮气效果与离线仿真限制，见[物理接口核对](docs/driving/physics.md)。

回放页的「技巧标记」可跳转到侧身、甩尾、弹射甩尾、进阶氮气出弯等快照。分析包中的 `skills.csv` 保留原始编号、中文名称及同帧按键。参见[技巧标记与训练说明](docs/recordings/skills.md)。

「全部技巧与状态」可搜索客户端编号 1–103。「氮气核对」按时间显示开启、按键、使用道具通知与赛车特性提示。支持的单人影子有可识别开启事件时，分析包包含 `nitro_audit.csv` 和 `nitro_summary.json`。参见[氮气证据和采样限制](docs/recordings/nitro.md)。

## 导入与回放

网页支持多选、拖入一批 REP 和分享图。逐个处理，失败项单独列出，可在当前文件结束后停止。打开[训练样本](http://127.0.0.1:8741/#dataset)按赛道、协议与模式查看去重后的记录、不同车手数、方向变化和技巧覆盖。也可直接运行 `python -m qqfc.training.dataset`。页面中的采集目标用于小规模试验规划。

打开[上传影子](http://127.0.0.1:8741/#upload)，选择或拖入单人 REP，或粘贴官方分享图，点击「一键解析」。REP 完全在本机处理。PNG、JPEG 图片由本机识别二维码，仅在地址符合已验证的腾讯分享格式时通过 HTTPS 获取录像。分享链接可能过期。

「影子文件」按地图分文件夹，展开后按完赛时间从快到慢排列。首行突出显示成绩，下方注明车手昵称和帧数。同一车手的多场录像分别列出，可搜索车手、赛道、编号或成绩。没有昵称时显示「未署名车手」。网页导入会在本机 `exports/影子文件/赛道名 (地图编号)/` 另存 REP，文件名包含成绩、昵称和文件摘要前缀。运行 `python -m qqfc.recordings.library` 可补齐已有导出，重复执行会复用相同副本。请勿公开这些录像、含昵称的页面或截图。

解析成功后会打开影子回放。可以下载比赛段 CSV、轨迹 JSON 和分析 ZIP。分析包按实际可用数据收录原始采样表、事件、赛道匹配、宠物效果和核对报告。车手署名仅供本机展示，不写入上述下载。原始账号字段及载荷留在本机 `exports/uploads/<文件摘要>/private/`。重复导入相同的 REP 会复用结果。自定义轨迹 JSON 仍只在当前页面生效。

网页限制为单文件 32 MiB、解包后 8 MiB、50,000 个数据包和 30,000 个移动快照。长录像可用命令行导出。没有对应赛道时只绘制轨迹。上传分析采用所启动版本目录内的地图数据，跨版本使用前需核对赛道。

用 `python -m pip install -e ".[qr,catalog]"` 安装可选依赖。REP 解析、轨迹转换和页面构建只用标准库。

```shell
python -m qqfc.qr poster.png exports/run_001
python -m qqfc.replay another.rep exports/run_002
python -m qqfc.viewer
```

每次导出使用新目录。二维码入口支持已验证的 QQ 游戏中心分享格式，会通过 HTTPS 获取指定录像。已有单人 4006、14924 和 [15327 移动快照](docs/recordings/replay.md)的实测样本。其他协议不保证可解析。可选的赛道、车辆、宠物索引见[元数据构建说明](docs/guides/catalog.md)。

### 训练前核对

用以下命令核对一个或多个完整录像导出目录。需要保留原始的 `private/` 子目录。重新构建后，「影子回放」里的「训练数据核对」会展示采样间隔、漂移键与车辆状态差异等结果。各项统计口径和训练建议见[训练数据说明](docs/training/training.md)。

```shell
python -m qqfc.recordings.audit exports/run_001
python -m qqfc.viewer
```

新版网页导入单人影子后，时间顺序可核对时，分析 ZIP 内附 `transitions.csv`。对已有导出或解压后的分析包，可单独运行 `python -m qqfc.recordings.transitions exports/run_001`，无需原始私有数据。该表统计漂移、氮气和小喷首次出现时附近的按键变化，包含事后观察，限离线诊断。字段说明及两份实测见[按键与效果核对](docs/driving/physics.md#用两份影子核对按键与效果)。

不同版本的目录可以分别构建和预览，例如 `python -m qqfc.viewer --exports exports/versions/1.59.0.60988` 和 `python -m qqfc.serve --exports exports/versions/1.59.0.60988 --port 8742`。版本目录需先准备好该版本的配置和资源。

### 自定义训练轨迹

可把模型输出的 CSV 转为轨迹 JSON，在「影子回放」页点击「导入轨迹 JSON」。最小输入为毫秒时间和世界坐标，Y 轴表示高度。

```csv
time_ms,x,y,z
0,0,0,0
100,0,0,1
200,0.1,0,2
```

```shell
python -m qqfc.viewer --csv path.csv --map 900001 --title "实验路线" --out route.json
```

`trajectory.v1` 需要整数 map_id 和按 t 严格递增的 frames 数组。每帧需有 t、x、y、z。可选方向 yaw 使用度，speed 为估算 km/h。查看器在相邻位置间插值，按角度最短路径转向，按键和状态沿用最近一次采样。导入的 JSON 存在当前标签页内，刷新后需要重新导入。

这套格式用于离线检查已有轨迹。只给按键还无法计算下一帧车身运动或碰撞，也无法将 JSON 直接导入官方客户端。训练前请阅读[协议、采样与标签说明](docs/recordings/replay.md)。

## 目录

开发时按[目录规范](CONTRIBUTING.md#目录规范)放置文件。常用入口 `qqfc.example`、`qqfc.replay`、`qqfc.qr`、`qqfc.viewer` 和 `qqfc.serve` 保持原名。旧命令仍可用，例如 `python -m qqfc.dataset` 和 `python -m qqfc.training.dataset` 运行相同的程序。

| 路径 | 内容 |
|---|---|
| `qqfc/catalog/` | 数据表、资源清单和赛道几何提取 |
| `qqfc/recordings/` | 影子归档、导入、回放事件和赛道匹配 |
| `qqfc/leaderboard/` | 榜单记录与影子采集 |
| `qqfc/training/` | 训练样本、响应分析、预测与评估 |
| `qqfc/observation/` | 统一车况、回放适配、画面和触控观测 |
| `qqfc/web/` | HTML、CSS、原生 JavaScript |
| `tests/`、`docs/`、`tools/` | 分组测试、[文档索引](docs/README.md)和独立环境探针 |
| `exports/assets/icons/`、`exports/assets/models/` | 本机导出的 WebP 图标和 GLB 模型 |
| `exports/` | 本机生成的索引、地图、录像目录和页面，Git 忽略 |
| `.analysis/` | 本机分析缓存，Git 忽略 |

## 贡献和数据范围

参见 [CONTRIBUTING.md](CONTRIBUTING.md)。项目与游戏发行方无隶属关系。源码未指定分发许可证，公开发布前需由权利人选定。游戏资源、第三方素材、账号数据和个人录像不随源码分发。不要将本地生成的完整页面或私人数据上传至公共仓库。
