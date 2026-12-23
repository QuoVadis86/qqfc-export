# QQ 飞车手游统一车况 v1

做决定时，AI 已经知道车辆的哪些情况，这些信息来自哪里、多久以前？同一时刻可以有可靠的仪表速度、稍旧的路线估计和未知的世界坐标。使用者按当前动作的要求挑选有效字段。

协议名为 `qqfc.vehicle_state.v1`。[Python 实现](../../qqfc/observation/vehicle_state.py)只依赖标准库。[完整 JSON 示例](vehicle-state.example.json)是人工构造的右弯片段，展示玩家仍按着 D、已经松开空格、车辆可能在漂移、氮气库存为零但加速效果仍在持续。示例中的时间和置信度不代表实测性能。

## 一条记录如何读

| 层级 | 约定 |
| --- | --- |
| 整局 | `run_id` 是本局唯一标识，重开就换。可选的 `map_id`、`vehicle_id`、`config_id` 分别记录地图、车型和配置版本。配置版本对应客户端、地图资源、改装、宠物、辅助与键位，未知时填 null |
| 快照 | `seq` 是本局递增快照号，`as_of_ns` 是组装快照的截止时刻。只包含当时已可用的观测 |
| 数据流 | `sources` 的键是稳定来源名，如 hud、road、keyboard。每个来源有独立的 `kind`、`seq` 和时间信息。两个模块处理同一张图但完成时间不同，可以用两个来源名 |
| 观测值 | `fields` 每项由字段名、`value`、`source`、`status` 和 `confidence` 组成。`source` 必须指向当前快照里的一条数据流。每个字段只选一个来源，比较路线时各自保留原始快照 |

**用途隔离**　`live` 接受 vision、telemetry、input，`simulation` 接受 simulation、vision、input，`offline` 可以包含 replay 和上述来源。telemetry 只表达结构化车况，获取方式另行验证。实战快照拒绝标为 replay 或 simulation 的来源。生产端必须如实标记来源，离线标签与未来结果不进入实战输入。

**缺失和有效性**　未提供的字段可直接省略。读到了用 observed，推断得到用 estimated。尝试识别却无法判定用 unknown，数据已知无效用 invalid，后两者的值和置信度都必须为 null。置信度为 0 到 1，无校准依据时不填。有效的 0、false 和未知是三种不同情况。识别器应报告实测可靠度，不同来源的置信度在校准前不直接比较。

## 时间、延迟与按键时长

- 时间戳用整数纳秒，时长用毫秒。实时模式用同一个主机单调时钟，离线或模拟模式可用从本局零点起算的逻辑时钟。不要把不同钟的原始数字直接相减。
- `source_clock` 和 `source_ns` 成对保留来源原始时钟名称和换算为纳秒的读数。没有源时刻就都留空。`observed_ns` 是已经可靠对齐到快照时钟的观测时刻。若无法校时就留空，不能拿收到时间代填。
- 实时数据流必须给出 `received_ns` 和 `ready_ns`，分别是主机收到和可供决策使用的时刻。已知时刻满足 `observed_ns ≤ received_ns ≤ ready_ns ≤ as_of_ns`。离线 REP 可不填收取与处理时刻。
- 年龄用决策时刻减去 `observed_ns`，处理用时用 `ready_ns - received_ns`。过期阈值由调用方按动作指定。只有原始来源时间而没有校时依据时，保留数据用于诊断，`usable()` 返回 None。
- 来源序号表示一次新的观测。重复读取同一次观测沿用原序号、时间和值。原始帧号会回绕时，生产端先展开为本局递增序号。用 `current.check_after(previous)` 比较相邻快照，检查混局、倒序和旧观测被重新打时间戳。丢帧允许跳号。
- `input.*_held_ms` 表示在该次输入采样时此键已连续按住多久，要求同一来源对应的键为 true。精确按下、松开、先后顺序仍要另存事件日志。一次按键可以完整落在两条快照之间，不能仅按快照数倒推时长。

## 字段字典

共 66 个可选观测字段。下表按前缀分组，例如 pose 组的 x_u 在 JSON 中写作 `pose.x_u`。u 指游戏距离单位，未经校准不当作现实米。方向角以 +Z 为 0°、朝 +X 旋转为正，绝对角度取 [0, 360)，相对角度取 [−180, 180)。右侧横偏为正。

| 分组 | 字段 | 含义与单位 |
| --- | --- | --- |
| pose | x_u、y_u、z_u、yaw_deg | 世界位置，Y 为高度。yaw 是车头朝向 |
| motion | vx_u_s、vy_u_s、vz_u_s、speed_u_s | 三轴速度和三维速度模长，单位 u/s |
| motion | hud_kmh、lateral_u_s、accel_u_s2 | 仪表显示的 km/h、相对车头的右向速度、速度模长变化率。显示速度不自动换算成世界速度 |
| motion | course_deg、slip_deg、yaw_rate_deg_s | 水平运动方向 atan2(vx,vz)、运动方向减车头方向后归一化的侧滑角、车头角速度。静止时运动方向和侧滑角可未知 |
| track | lap、checkpoint、point_id、curve_id、progress_pct | 圈号、检查点、参考点、曲线编号、地图进度 0–100。参考点与检查点独立 |
| track | offset_right_u、heading_error_deg、bend_distance_u、fork | 相对参考线的横偏、道路方向减车头朝向、沿当前路线距下一入弯点的非负距离、前方是否分岔 |
| track | bend、phase、lateral | 弯向 left/right/straight，路段 approach/entry/apex/exit/straight，横向位置 left/center/right。只有相对判断时可以省略精确坐标 |
| car | drifting、drift_phase、airborne | 漂移状态、子阶段 none/normal/sideways/sliding、腾空状态。只知道在漂移时不强填子阶段 |
| car | wall_collision、car_collision、reset_count | 撞墙、撞车、已确认的复位次数。原始计数含义未核实前不直接套用 |
| boost | charge_ratio、nitro_count、slot1_ready、slot2_ready | 已校准的集气比例 0–1、氮气库存、两槽各自是否可用。不把未校准的 power_raw 填成比例 |
| boost | nitro_active、nitro_remaining_ms、mini_active、mini_remaining_ms、mini_ready | 氮气和小喷的生效状态、各自剩余效果时长、小喷是否可用。不能用效果位表示按钮资格 |
| skill | marker_id | 当时可见的[技巧标记编号](../recordings/skills.md)。0 只表示没有非零标记，不能推断没做操作 |
| race | phase、focused、localized | 比赛阶段 countdown/racing/paused/finished/outside、游戏窗口是否有操作焦点、当前赛道定位是否可信 |
| input | A、D、S、SPACE、E、Q 及各自的 _held_ms | 本机输入状态和按住时长，仅允许 input 来源。Q 绑定两个氮气触点，记录一次意图 |
| button | left、right、drift、side_drift、brake、mini、prop1、prop2、reset | 游戏侧可观察的按键位。与电脑按键分别记录，两个道具槽不能由 Q 直接推断 |

## 读取示例

在项目根目录执行以下 Python 代码。30 毫秒仅为演示筛选规则，本协议没有预设控制周期或统一有效期。

```python
from pathlib import Path
from qqfc.observation.vehicle_state import VehicleState

state = VehicleState.from_json(Path("docs/observation/vehicle-state.example.json").read_text("utf8"))
assert state.usable("motion.hud_kmh", max_age_ms=30) == 285
assert state.usable("input.SPACE", max_age_ms=30) is False
assert state.usable("car.drifting", max_age_ms=30) is None  # 路况信息已过去 50 ms
assert state.usable("car.drifting", max_age_ms=60) is True
assert state.usable("boost.nitro_count", max_age_ms=30) == 0
assert state.usable("pose.x_u", max_age_ms=30) is None
```

如果决策发生在组装快照之后，传入同一时钟的 `now_ns`，让排队时间也计入年龄。需要置信度门槛时传入 `min_confidence`，未提供置信度的读数不会通过。检查缺失请用 `is None`。

## 与项目已有数据的关系

后续[回放适配器](../../qqfc/observation/replay_state.py)在首次 30 项核对的基础上增加了运动方向、侧滑角、侧向速度、车头角速度与速度变化率。当前覆盖和实时仪表限制详见[训练广场实测](phase1-observation.md)。

画面来源 `hud` 的 `mini_ready`、`slot1_ready`、`slot2_ready` 用按钮亮灭估计，标记为 `estimated`，尚未通过按键触发验证。灰瓶计入 `nitro_count`，对应槽的亮灭估计为 false。画面不能确认时保留 `unknown`，不能据此填写 `input`、`*_active` 或 `*_remaining_ms`。当前画面源未校时，`usable()` 仍返回 None。

本结构保留原始可用信息。[controls.v1](../training/controls.md) 是旧的 100 毫秒训练样本，连续历史、道路前视和训练标签继续由其自身逻辑生成。新结构没有覆盖旧样本、修改模型或决定采集通道。

本轮用 8 场天工水城影子的 9,517 帧做离线兼容核对。每帧映射 30 项，包括位置与朝向、速度向量及模长、游戏侧按键、漂移与腾空、两种碰撞、赛道信息、喷气生效和技巧标记。参考点、曲线、地图进度和横偏标为估计。逐帧通过结构校验、相邻检查与 JSON 往返。松键前仍处于漂移的 279 次中，192 次松键帧仍在漂移。以上仅验证数据表达能力。下一步再按[两条观测路线](phase1-observation.md)验证真实来源。
