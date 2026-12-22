# 本地元数据

以下为已验证客户端的本地读取流程。文件路径、包名和 Unity 序列化布局会随版本变化。仅处理自己有权分析的文件。远端下载不是提取地图或宠物的前提。

## 准备输入

本节是可选步骤。先在游戏中下载需要的资源，准备自己有权读取的 Android 安装包副本。已持有文件时将其放在 `.analysis/base.apk`，只读 APK 可以跳过连接设备的步骤。只生成影子回放无需这些材料。

### 从本机模拟器准备输入

安装 Android Platform Tools 并在模拟器中启用 ADB。以下 PowerShell 命令适用于只有一台已授权设备的环境。检查 `adb devices` 仅显示一个状态为 `device` 的目标再继续。获取不到路径或系统拒绝读取时，请改用自己的本地安装包。

```powershell
adb devices
New-Item -ItemType Directory -Force .analysis | Out-Null
$apk = adb shell pm path com.tencent.tmgp.speedmobile | Where-Object { $_.Trim().EndsWith('/base.apk') } | Select-Object -First 1
if (-not $apk) { throw '找不到游戏 base.apk' }
if (Test-Path .analysis/base.apk) { throw '已有安装包，请使用新的工作目录' }
adb pull ($apk.Trim() -replace '^package:', '') .analysis/base.apk
```

### 建立资源索引

安装可选依赖。下列操作扫描包内及模拟器外部已安装的资源，可能需要较长时间和临时磁盘空间。

```shell
python -m pip install -e ".[catalog]"
python -m qqfc.catalog.inventory --device --save-config
python -m qqfc.catalog.names .analysis/a6.ab
python -m qqfc.catalog.pets .analysis/a6.ab
python -m qqfc.catalog.courses
python -m qqfc.viewer
```

`--save-config` 以三张表的名称搜索配置包，优先使用设备外部文件，保存为本地别名 `.analysis/a6.ab`。不同版本的实际文件名会变化。若已有确认过的配置包，手工放到该路径并省略 `--save-config`。如果只有几何索引，仍可先运行 courses 和 viewer 查看路线。多个候选冲突或已有不同配置时停止，避免静默混用。

只用 APK 的几何数据时，省略 inventory 的 --device，并为 courses 增加 --apk-only。已有地图 JSON 时运行 `python -m qqfc.catalog.courses --rebuild` 仅更新预览目录。提取脚本优先读取外部资源，保留已存在的同编号配置。更换版本时用新的输出目录并核对 course_sources.json 的版本冲突。

## 可选图标与赛车模型

在赛道和宠物目录生成后运行以下命令。依赖可用 `python -m pip install -e ".[catalog]"` 安装。只分析安装包时省略两个 `--device`。客户端更新或在游戏中下载新资源后，用 `--rescan` 刷新候选文件清单。旧版本的导出建议分目录保存。

```shell
python -m qqfc.catalog.vehicles .analysis/a6.ab
python -m qqfc.catalog.icons --device --rescan
python -m qqfc.catalog.models --device --rescan
python -m qqfc.viewer
```

- `vehicles.json` 按物品 ID 关联 VehicleConfig、ItemConfig 和厂商信息。本次有 811 条载具记录，包含滑板、摩托和机甲，33 条有明确名称。模型编号相同的物品可复用同一文件。
- `icons.json` 通过物品 ID 和宠物形态关联图片，`file` 相对于 `exports/assets/`。优先使用 icon，缺失时使用 show。导出为保留透明度的 WebP。按文件去重后本次共 579 张赛车图、804 张宠物图。7 张赛车图与 6 张宠物图无法确认物品 ID，在对应库内搜索「未关联」即可查看。
- `models.json` 记录模型编号、来源、顶点、三角面及车漆匹配结果。仅处理 NCAR 车身，按 FBX 文件名或包内唯一编号关联 `Car_Lod0_Mesh`，同编号保留面数最多的候选。将坐标手性、面序和 UV 转成 glTF 2.0，导出为单文件 GLB。只对同编号的车漆图做近似匹配，分配给面数最多的子网格。其余使用中性材质。独立轮组、挂件、灯效、骨骼和原版着色器未完整还原。网格不含车辆动力学或碰撞参数。
- 本次检测到 35 个车身资源编号，共 44 份 GLB，包含皮肤版本。其中 29 份带同编号的车漆图。页面内嵌本地资源，无 WebGL 时回退为简化网格预览。仅有图标时，在游戏内加载对应资源后可重新扫描，能否提取取决于本地文件和命名方式。

## 统计口径

配置表与已生成的网页可能来自不同版本。下表区分两次本机读取结果。新版只重新核对了名称、宠物、载具三张配置表，几何与图标数量请按实际下载内容验收。

| 配置来源 | 赛道名称记录 | 宠物编号 | 宠物等级配置 | 载具记录 |
| --- | ---: | ---: | ---: | ---: |
| 原始浏览页样本 | 366 | 364 | 10,668 | 811 |
| 1.59.0.56365 本地配置包 | 369 | 368 | 10,788 | 820 |

原始浏览页的详细统计如下。

- RoadMapConfig 有 366 条，含引导、活动和测试场景。几何索引有 199 个编号，其中 195 个有名称匹配。两表以编号合并后显示 370 项。未确认全部可用于比赛。
- 赛道原始点数 136,169，检查点 17,860，复位点 38,662。预览每段最多使用 250 个点，分析用完整 config.json。编号 139 的点 595 和编号 5500 的点 331 的 MapPercent 无效，保存为空值。
- PetLevelUpCfg 共 10,668 条等级配置，覆盖 364 个宠物编号。317 个编号有名称。优先使用 BWHomePetSkillCfg，另参考 PbPetConfig 与 PbPetAdjustConfig。不同来源的名称保留在 name_sources。PetShapeCfg 仅用于展示形态。未命名项显示编号。
- 表中静态技能参数与录像里的开局增益可能不同。宠物技能等级、状态实例和效果持续时间对应不同字段。没有标注的行为不要当成负样本。

## 数据边界

`exports/catalog` 中 names.json、courses.json、pets.json 是页面构建输入。`exports/maps/<id>` 为完整分析数据。录像输出的 private 子目录含原始身份信息。构建器只选择轨迹字段及宠物时段，页面标题可能包含本机录像目录名。
