# 弯心 · QQFC Export

一个本地赛道与录像数据浏览器。支持从本机数据表构建赛道和宠物目录，解析已验证的单人 REP 文件，查看车辆轨迹、按键快照和宠物状态。浏览器端不依赖游戏客户端或第三方 CDN。

## 快速开始

需要 Python 3.10 或更新版本。在仓库根目录运行以下命令即可生成合成数据示例。双击 `exports/demo.html` 即可查看，无需游戏或账号。

```shell
python -m qqfc.viewer --demo
python -m unittest discover -v
```

首次克隆就能运行以下命令，无需安装游戏或提取赛道。打开[本机上传页](http://127.0.0.1:8741/#upload)导入自己的单人 REP，按 Ctrl+C 结束前台服务。直接打开 `exports/index.html` 可离线查看构建时的数据。

```shell
python -m qqfc.viewer
python -m qqfc.serve
```

## 本地资源预览

### 蓝叠练习局触摸采集

先打开 QQ 飞车手游的练习场，在仓库根目录运行 `python -m qqfc.touch` 检查设备。开始前松开所有按键，运行 `python -m qqfc.touch --record 20` 做一次 20 秒短测，切回蓝叠操作。依次用鼠标点左转、用映射键点右转、同时按方向和漂移、最后短按小喷和氮气。预留一两秒让松开事件写入，再等自动停止。按 Ctrl+C 可提前结束，但未写入的末尾一批事件可能丢失。正式跑图可把时长改成 180 秒。

默认使用 `adb -s emulator-5554`，可用 `--serial` 指定另一台已连接的蓝叠。只读蓝叠虚拟触屏的多点事件。采集时定期检查安卓前台与屏幕尺寸，检测到离开游戏就停止。请只在练习场使用，期间不要输入聊天或账号信息。原始触点 CSV 存在 `exports/touch/`，不随分析包分享。

用 `slot` 和 `contact` 区分同时按住的触点。每次按住的时长等于对应 `up` 与 `down` 的 `device_us` 差除以 1000，单位为毫秒。`since_first_ms` 以首次采到的触摸为零，仍需与影子比赛时钟对齐。坐标按安卓屏幕尺寸换算，空坐标代表设备未上报该轴。若只有鼠标触摸有记录，映射按键可能绕过此触摸设备，不能把空白当作松键。

时间戳及触点解析依据 [Android getevent](https://source.android.com/docs/core/interaction/input/getevent) 和 [Linux 多点触摸协议](https://docs.kernel.org/input/multi-touch-protocol.html)。

### 资源与回放

按[元数据构建说明](docs/catalog.md)生成可选资源后，打开[赛车库](http://127.0.0.1:8741/#car)，选择「有模型」，拖动旋转、滚轮缩放、双击复位。部分赛车可切换皮肤。点击「导出 GLB」保存当前静态模型。赛车图标和宠物形态图可直接下载为 WebP。

关于客户端 1.59.0.56365 的 Havok 世界步进、漂移状态、氮气效果与离线仿真限制，见[物理接口核对](docs/physics.md)。

回放页的「技巧标记」可跳转到侧身、甩尾、弹射甩尾、进阶氮气出弯等快照。分析包中的 `skills.csv` 保留原始编号、中文名称及同帧按键。参见[技巧标记与训练说明](docs/skills.md)。

「全部技巧与状态」可搜索客户端编号 1–103。「氮气核对」按时间显示开启、按键、使用道具通知与赛车特性提示。支持的单人影子有可识别开启事件时，分析包包含 `nitro_audit.csv` 和 `nitro_summary.json`。参见[氮气证据和采样限制](docs/nitro.md)。

## 导入与回放

打开[上传影子](http://127.0.0.1:8741/#upload)，选择或拖入单人 REP，或粘贴官方分享图，点击「一键解析」。REP 完全在本机处理。PNG、JPEG 图片由本机识别二维码，仅在地址符合已验证的腾讯分享格式时通过 HTTPS 获取录像。分享链接可能过期。

解析成功后会打开影子回放。可以下载比赛段 CSV、轨迹 JSON 和分析 ZIP。分析包按实际可用数据收录原始采样表、事件、赛道匹配、宠物效果和核对报告。身份字段、原始载荷和原始录像留在本机 `exports/uploads/<文件摘要>/private/`，不通过页面提供下载。该目录包含个人信息。重复导入相同的 REP 会复用结果。自定义轨迹 JSON 仍只在当前页面生效。

网页限制为单文件 32 MiB、解包后 8 MiB、50,000 个数据包和 30,000 个移动快照。长录像可用命令行导出。没有对应赛道时只绘制轨迹。上传分析采用所启动版本目录内的地图数据，跨版本使用前需核对赛道。

用 `python -m pip install -e ".[qr,catalog]"` 安装可选依赖。REP 解析、轨迹转换和页面构建只用标准库。

```shell
python -m qqfc.qr poster.png exports/run_001
python -m qqfc.replay another.rep exports/run_002
python -m qqfc.viewer
```

每次导出使用新目录。二维码入口支持已验证的 QQ 游戏中心分享格式，会通过 HTTPS 获取指定录像。单人协议 4006 和 14924 已有实测样本。其他协议不保证可解析。可选的赛道、车辆、宠物索引见[元数据构建说明](docs/catalog.md)。

### 训练前核对

用以下命令核对一个或多个完整录像导出目录。需要保留原始的 `private/` 子目录。重新构建后，「影子回放」里的「训练数据核对」会展示采样间隔、漂移键与车辆状态差异等结果。各项统计口径和训练建议见[训练数据说明](docs/training.md)。

```shell
python -m qqfc.audit exports/run_001
python -m qqfc.viewer
```

新版网页导入单人影子后，时间顺序可核对时，分析 ZIP 内附 `transitions.csv`。对已有导出或解压后的分析包，可单独运行 `python -m qqfc.transitions exports/run_001`，无需原始私有数据。该表统计漂移、氮气和小喷首次出现时附近的按键变化，包含事后观察，限离线诊断。字段说明及两份实测见[按键与效果核对](docs/physics.md#用两份影子核对按键与效果)。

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

这套格式用于离线检查已有轨迹。只给按键还无法计算下一帧车身运动或碰撞，也无法将 JSON 直接导入官方客户端。训练前请阅读[协议、采样与标签说明](docs/replay.md)。

## 目录

| 路径 | 内容 |
|---|---|
| `qqfc/catalog/` | 数据表、资源清单和赛道几何提取 |
| `qqfc/replay.py`、`qr.py`、`pet.py`、`track.py` | 回放解析、分享图读取、技能时段和空间匹配 |
| `qqfc/web/` | HTML、CSS、原生 JavaScript |
| `qqfc/viewer.py`、`serve.py` | 轨迹转换、离线页面构建和本机预览 |
| `tests/`、`docs/` | 自动测试、数据说明和分析依据 |
| `exports/assets/icons/`、`exports/assets/models/` | 本机导出的 WebP 图标和 GLB 模型 |
| `exports/` | 本机生成的索引、地图、录像目录和页面，Git 忽略 |
| `.analysis/` | 本机分析缓存，Git 忽略 |

## 贡献和数据范围

参见 [CONTRIBUTING.md](CONTRIBUTING.md)。项目与游戏发行方无隶属关系。源码未指定分发许可证，公开发布前需由权利人选定。游戏资源、第三方素材、账号数据和个人录像不随源码分发。不要将本地生成的完整页面或私人数据上传至公共仓库。
