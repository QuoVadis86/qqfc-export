# QQ 飞车手游影子数据导出

## 15327 单人移动快照

2026-12-23 本机天工水城样本的描述区长 134 字节，玩家成绩字段组后有 21 字节扩展。描述区与冲线消息均为 79,000 ms，结算地图 206。1,406 条 3019 消息可按已有布局解出 1,234 条移动和 172 条加速，其中比赛段 1,188 条移动，序号连续，检查点一致 1,122 条。未漂移时有方向变化的单向按键与转向符合 479/480。训练前还检查描述区玩家与移动、冲线身份一致，结算人数为一，相关控制包协议一致。

上述数字仅对应首份 79.000 秒样本。另有 7 场同组影子通过完整性检查。按键含义沿用已有位定义，未做同局触控校准。首份样本保留 63 条未知 6717 消息，未将它们用于特征。14924 专用的集气换算、宠物参数和赛车特性匹配未扩展到此版本。仅按协议和玩法分组比较。

## 从官方分享图导出

### 天工水城赛道与雀焰女王

- 交互轨迹图 (`exports/tiangong_84510/track.html`) 可在浏览器本地打开。图表专用于本次 84.510 秒样本。
- 比赛快照与地图、宠物状态 (`exports/tiangong_84510/race_with_track.csv`) 包含 1,268 条记录。脚本会自动对齐本地已有配置的同编号单人地图。没有缓存地图时仍能导出录像和适用的宠物事件。
- 参考线 (`exports/maps/206/track.csv`)、检查点 (`exports/maps/206/checkpoints.csv`)、复位点 (`exports/maps/206/resets.csv`) 与 原始赛道配置 (`exports/maps/206/config.json`) 来自 APK 中的 `assets/IFS/AssetBundles/27/2778d9c3e5a269448745f7e7352afe6d`，Unity 资源路径为 `assets/artwork/environments/e_canyonrapids/model/pick/checkpointconfig.asset`。MapId=206，Crc32=1586404981。使用 UnityPy 1.25.4 读取序列化配置，未导出美术模型。其他地图需要先定位对应的 CheckPointConfig 资源。
- 宠物效果 (`exports/tiangong_84510/pet_effects.csv`) 和 事件核对结果 (`exports/tiangong_84510/pet_summary.json`) 由 qqfc.recordings.pet 从已核对的单人 14924 布局提取。只识别显式状态消息，无法匹配某个效果不代表宠物未装备。

**空间匹配**　配置包含 905 个主线点，174 个支线点，4 个分岔口，115 个检查点和 459 个复位点。Nearest point 按世界坐标三维距离独立选择。与包内检查点完全一致的有 1,206 / 1,268 条。cp_match=0 时建议结合前后点和分支连接检查，尤其是飞跃、近距离岔道和过检查点的时刻。lateral_right 向右为正，left_width_signed 为负或零。curvature_xz 是同曲线相邻方向角差除以曲线距离，正值右转，端点留空。左右宽度是导航参考值，实际墙体碰撞面未验证。

**被动判定**　本例描述头 pet_id=0。实际依据为 131 开局配置及 3529、3537 消息中的 ENMST_PetSkill=2、宠物编号、特性编号、状态索引和实例 ID。按同一实例配对后得到 2 条启动消息、3 个状态、2 个匹配结束。另有 61 条空状态列表的结束消息，未计为新触发。pet_status_ids 格式为 宠物ID/特性ID/状态索引，时间采用左闭右开。没有匹配到结束的状态延续标记至本段末尾，同时计入 pet_no_end_count。限时增益和氮气实际使用时间应分开处理。

本机 IFS 资源 `a6/a6a569b69a1e5e1d89d53212396f3afa` 的 PetShapeCfg 和 PetLevelUpCfg 对应宠物 27484 雀焰女王。开局包体偏移 4190、4391 两处触发类型均为 1001。10 级尾挂增强和 30 级两项被动于 120 ms 启动。自动集气每秒 12%，5,135 ms 结束。氮气增强于 30,111 ms 结束。按本场协议的 1005 参数缩放，限时速度增量为 5.851 km/h，动力参数 +9。本机静态等级表的标称速度增量为 5.5 km/h，二者有差异，原因未确认。导出保留开局参数原值，不能当成实际车速差。

复用已有导出时可执行以下命令。重新从 Unity 资源提取时给 qqfc.recordings.track 追加 `--bundle 路径`，需要 UnityPy。已有 JSON 的对齐过程只用标准库。

```powershell
python -m qqfc.recordings.pet exports/tiangong_84510
python -m qqfc.recordings.track exports/tiangong_84510
```

### 二维码用法

已用用户提供的天工水城完整分享图实测。可以把图片直接交给脚本。图片入口在本机使用 OpenCV 4.13 和 NumPy，单独读 REP 只需要 Python 3.10 以上标准库。

```powershell
python -m qqfc.qr .\poster.png .\exports\new_qr_run
python -m unittest -v
```

图片在本地识别。二维码是 QQ 游戏中心跳转链接，gamedata 以 QsmShareRecord- 开头，后面是腾讯云对应的 RenewableRecord 文件地址。脚本只向已匹配的录像域名和路径发起 HTTPS 下载，不打开游戏中心链接，不发送二维码中的归因参数，不使用账号或 Cookie。只验证过本样本的分享格式，链接过期、变更域名、不同分享类型或登录限制都可能导致无法下载。

### 天工水城实测结果

协议 14924，地图 206，描述区和冲线消息均为 84,510 ms，和分享图一致。解压后 220,906 字节，2,066 个包可原样重组。 校验摘要 (`exports/tiangong_84510/summary.json`)

| 文件 | 内容 |
|---|---|
| 比赛段快照 (`exports/tiangong_84510/race_frames.csv`) | 按 time_ms ≤ 84510 选取 1,268 条，保留所有原始列供训练前筛选 |
| 全部快照 (`exports/tiangong_84510/frames.csv`) | 1,299 条，序号连续，含成绩之后的 31 条，间隔 25–87 ms，中位数 67 ms |
| 加速事件 (`exports/tiangong_84510/events.csv`) | 203 条，含事件时间与加速状态掩码 |
| ECU 能量 (`exports/tiangong_84510/ecu_energy.csv`) 和 主动特性 (`exports/tiangong_84510/active_feature.csv`) | 各 25 条，按 elapsed_ms 对齐 |
| 行为同步 (`exports/tiangong_84510/behavior.csv`) 和 碰撞事件 (`exports/tiangong_84510/collision.csv`) | 168 条行为消息的操作类型与载荷索引，1 条事件 ID 11 的索引 |
| 包索引 (`exports/tiangong_84510/packets.csv`) 和 私有原始数据 (`exports/tiangong_84510/private/`) | 通过 offset 找到 packets.jsonl 中每条消息。特性起止、行为内部参数及部分配置只保留了原始载荷。私有目录含身份信息 |

新版 power_raw 的高字节按 0–255 换算为 power_1000，低字节单独保存。普通地图解码后，相邻位移除以时间再除以末点速度的中位数约 0.9998（速度大于 10）。这支持位置与速度的尺度一致，未验证与仪表读数的换算。

比赛段 279 条漂移状态中有 129 条没有漂移键位。在加速事件中观察到氮气效果从关闭到开启 23 次，其中 13 次在前后 100 ms 内有道具一键位从 0 到 1。不能把全部生效事件标注为点击。按键是离散快照，部分高位代表附加状态。建议下一次用已知操作顺序的短录像配合触控显示录屏校准短按、按键布局及自动触发。不要把全表原样作为模型输入，按键位及其派生列会泄漏标签。

## 本机教学样本

在蓝叠的 `com.tencent.tmgp.speedmobile` 1.58.0.50557 上只读检查。检查时 `MatchVideos`、`TempMatchVideos` 和 `Download/AIShadowFile` 为空。本机样本是 `TeachMatchVideos/1_1565793308159.rep`，协议 4006，地图 ID 1，单人。以下统计仅适用于这段教学回放。

## 数据在哪里

| 文件 | 用途 |
|---|---|
| frames.csv (`exports/teach_4006/frames.csv`) | 995 条车辆快照。按玩家和 time_ms 排列，保留原始按键位和状态位 |
| events.csv (`exports/teach_4006/events.csv`) | 201 条加速状态事件。保留事件内部时间和外层时间 |
| packets.csv (`exports/teach_4006/packets.csv`) | 1,199 个包的类型、长度和解压后文件偏移 |
| summary.json (`exports/teach_4006/summary.json`) | 版本、成绩、包数、间隔、文件摘要和重组校验结果 |
| private (`exports/teach_4006/private/`) | 原始 REP、data.bin、描述头、全部包体和单独拆出的开局、倒计时、结算包。含角色标识等信息，只供本地核对 |

`private/header.json` 中的 raw_hex 和 `private/packets.jsonl` 中的包头字段、payload_hex 可重组整个 data。脚本在导出后回读这两个文件，与解压结果逐字节比较。原 ZIP 也保存在 original.rep 中。CSV 只用本文件内的玩家序号。导出目录和本地分析目录都已加入 .gitignore。

## 客户端如何生成回放

1. 客户端读回放描述和初始比赛数据，恢复赛道、参赛者及初始配置。教学样本后续是倒计时、移动、事件、结算等消息。
2. 移动记录给出某个比赛时间的车身位置、旋转、线速度、按键和状态。普通回放通过相邻记录插值求出显示时刻的姿态。因此渲染帧率可以高于记录频率。
3. 回放更新车辆、集气、道具槽和按键显示。加速事件沿独立时间线处理。仅靠按键重新模拟物理会忽略这些同步数据。

以上来自本机文件及安装包静态分析，未对运行中的游戏做注入或修改。客户端还包含高精度回放和逐帧输入相关类型，本样本没有找到独立逐帧触摸流。

## 如何使用这些列

| 字段 | 解释与限制 |
|---|---|
| time_ms、elapsed_ms、dt_ms | 内层比赛时间、外层回放时间、同一玩家距上条快照的毫秒数。采样间隔 74–125 ms，中位数 100 ms |
| seq、seq_gap、after_score | 发包序号、相邻序号之间的缺口、时间是否超过描述头成绩。成绩 98,604 ms，末条 99,509 ms，有 10 条超过成绩 |
| x/y/z、vx/vy/vz、speed | 世界坐标、线速度分量、速度模长。speed_kmh_est 按每单位 1 米估算，未和游戏仪表逐帧校准 |
| rot_*_deg、yaw_rate、gravity_*_deg | 车身欧拉角、偏航角速度编码的还原值、外部重力旋转角。跨 0° 时注意环绕 |
| lap、checkpoint、reset_count、power_raw | 协议中的圈数、检查点、重置计数和能量原值。不同版本的能量编码可能不同 |
| acc_0..2、steering_0..2 | 两组打包的物理参数分量。含力和漂移相关参数，不应直接作为三轴加速度或方向盘输入。特殊状态会复用分量 |
| key_*、keys_hex、key_bit_0..31 | 按键快照候选标签、原始掩码和逐位展开。左右键为位 1、2，道具一为 3 或 4，小喷为 7 或 8，刹车为 9 或 10，复位为 11 或 12，漂移为 13 或 14。位从 0 起算。道具一不一定是氮气。高位会被复用，保留原位值 |
| state_*、state_hex | 车辆状态标志与原始掩码。小喷、氮气、漂移、腾空分别参考位 4、8、14、15。映射取自本机安装版，旧样本中未触发或用途不明的位需要另行验证 |
| event_time_s、extra_velocity_hex、boost_* | 加速事件载荷内时间、额外速度状态掩码和拆分位。按 time_ms 与快照对齐，内部时间并不等于外层时间。它们描述效果，不能当成点击时间 |

例如 402 ms 时，keys_hex 为 0x4004，右转和漂移位同时为 1。到 901 ms 时，左转位为 1、漂移键位为 0，漂移状态仍为 1。全段漂移键位出现 131 次，漂移状态出现 349 次，其中 227 次没有漂移键位。这里统计的是采样点，无法还原两次采样之间短按的准确次数与时刻。

训练时建议先排除 after_score=1 的记录，用连续历史状态预测后续动作。不要把 keys_hex、key_bit_* 或同一时刻其他按键列混入状态特征。若需要加速事件，只关联目标时刻之前已发生的事件。按整场比赛划分训练与验证集，避免相邻快照泄漏。新录样本可用直道依次左转、右转、短刹、漂移、松键、小喷及用氮气做对照，长按几百毫秒更容易核对。

## 复用

Python 3.10 以上，仅用标准库。输出目录需要是新路径，避免覆盖已有导出。

```powershell
python -m qqfc.replay .\new.rep .\exports\new_run
python -m unittest -v tests.test_export
```

本版解码已核对的单人 4006 和 14924 布局。其他协议如果沿用相同包头，会保留包索引和原始内容并提示未识别。容器、包头或长度不兼容时会报错。不能据此推断新版缺少操作数据。

## 可核对的依据

- E1　安装包 SHA-256 为 `1fd88a3ae7fe1073bd7d73f29e89c79e0009009dde470ffaf1f823b1b7bb2a5e`。从 APK 的 `assets/IFS/ExtraFiles` 读取 IL2CPP 元数据和 arm64-v8a 库，下列地址仅对应此包。
- E2　元数据中的 MatchVideoDesInfo、MatchVideoPlayerInfo、VideoMsgPack、TransferPara、P2PTransInfo、MoveTransInfo2、EventTransInfo 对应回放描述和包结构。教学样本从解压偏移 150 起按大端 u16 消息号、u32 时间、u32 长度解析，至 123,129 字节结束。消息 3019 的内层类型 3 为移动，2 为事件。该样本事件 ID 均为 1，末 8 字节按小端 float32 + uint32 解读。
- E3　MoveMsgSyncHelper.DeCompressSyncPkg 位于 0xfd36898，普通地图调用 NssDataCompress.Bits64ToVec3 和 Int32ToQuat。向量按高到低拆成 3 个 21 位分量，每个包含符号、13 位整数和 7 位百分位。大地图另有分支。本样本速度大于 10 时，相邻位移除以时间再除以末点速度的中位比值约为 1.002。
- E4　ReplayMoveAlgm.NormalReplayUpdate 在 0xfa807bc 调用 ReplayInterAlgm.Interpolation，后者调用 Vector3.Lerp、Quaternion.Slerp 等。ReplayMoveProcess.Update 在 0xfa72f34 调用 MoveVehicle、UpdateNitrogenCollect、UpdateKeyState 等。ReplayEventProcess.Update 在 0xfa737d8 读取事件并调用 OnNetEventPkg。
- E5　ReplayMoveProcess.UpdateKeyState 遍历 32 位。按键名参考 MatchInputKeyType，车辆状态采用 MoveMsgSyncHelper 常量，加速事件采用 VehicleEventID、NssBoostEventData.GetState 及 ExtraVelocityType。现有按键含义为跨版本推定，尚未经用户实录逐键核对。
- E6　原始包头与包体完全保留。开局的深层车辆配置、部分结算字段、旧协议保留位没有逐项命名。字节一致性校验覆盖保存完整性，无法证明所有字段语义。
