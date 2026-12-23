# 从新电脑到第一份离线分析

目标是让新电脑可以自行生成样例、解析、验证、查看轨迹并重复分析。请从仓库根目录运行命令。若只需要 REP 和本地网页，完成第一、二节即可。

## 1. 获取项目

安装 Git、Python 3.10 以上和现代浏览器。在 Windows PowerShell 中运行以下命令。

```powershell
git clone https://github.com/QuoVadis86/qqfc-export.git
cd qqfc-export
python --version
git rev-parse HEAD
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

如系统不允许运行激活脚本，后文可用 `.\.venv\Scripts\python.exe` 代替 `python`。macOS 和 Linux 使用 `python3 -m venv .venv` 和 `source .venv/bin/activate`。从源码目录运行核心功能无需下载其他 Python 包。要在不同电脑得到相同代码，请记录上面的提交号并在另一份干净克隆里执行 `git checkout 提交号`。

## 2. 跑通无账号样例

```shell
python -m unittest discover -v
python -m qqfc.example
python -m qqfc.viewer
python -m qqfc.serve --port 8741
```

1. 测试最后应为 `OK`。缺少私人样本时会跳过对应集成测试。合成导入测试必须通过。
2. 浏览器访问 [http://127.0.0.1:8741/#upload](http://127.0.0.1:8741/#upload)。选择 `exports/example-a.rep`，点击「一键解析」。仓库首次运行时赛道库、车辆库、宠物库为空。
3. 点击「甩尾漂移」应跳到 1.200 秒。展开「氮气核对」，2.500 秒有道具一按键，6.000 秒未采到按键。人工样例特意保留这种差异。4 条技巧和 81 帧仅用于验证显示与解析。
4. 下载「分析包 ZIP」，检查有 `frames.csv`、`skills.csv`、`nitro_audit.csv`、`audit.json` 和 `trajectory.json`。文件清单不应出现 `private/`。刷新页面应能重新打开已导入的记录。
5. Ctrl+C 停止服务。也可在第二个终端按下节运行命令行分析。

## 3. 命令行复现与核对

网页上传使用内容摘要命名目录。下列流程生成另外两个具有固定名称的目录，方便批量分析。为了避免覆盖，每次 `replay` 都需要新的输出目录。如果已运行过这段命令，可直接从 `audit` 继续。

```shell
python -m qqfc.replay exports/example-a.rep exports/example-a
python -m qqfc.replay exports/example-b.rep exports/example-b
python -m qqfc.recordings.audit exports/example-a exports/example-b
python -m qqfc.recordings.transitions exports/example-a exports/example-b
python -m qqfc.viewer
```

| 验收文件 | 每份样例的预期值 |
| --- | --- |
| `summary.json` | 协议 4006，地图 900001，时长 8000 ms，86 个包 |
| `audit.json` | `byte_exact=true`、`movement_count_matches=true`、81 帧、0 个序号断点 |
| `skills.csv` | 编号依次为 22、29、3、66 |
| `nitro_summary.json` | `onsets=2`、`key_rises=1`、`matched=1` |
| `transitions.csv` | 2 条漂移开始，2 条氮气开启 |

直接打开 `exports/index.html` 可查看已构建的两条轨迹。点击「影子回放」并选择目录名。上传和下载历史仍需要本机服务。样例的轨迹、按钮和事件全部由程序构造，仅供本工具测试，不要导入游戏。

## 4. 换成自己的影子

优先用游戏中保存的单人 REP 文件。可将文件放到 `exports/input/`，也可以从网页直接选择。二维码入口需安装额外依赖并联网，使用真实且仍有效的官方 PNG 或 JPEG 分享图。下面两条导入命令任选其一，并将路径改成自己的文件。

```shell
python -m qqfc.replay exports/input/lap.rep exports/lap-01
```

```shell
python -m pip install -e ".[qr]"
python -m qqfc.qr exports/input/poster.png exports/lap-01
```

核对目录时把第 3 节的两个样例目录换成 `exports/lap-01`。先看 `summary.json` 的协议、成绩、快照数和警告。单人 4006、14924 和 15327 已有移动快照样本，其他协议可能只保存原始包。身份、账号和原始包在本机 `private/`。截图、二维码、原始录像和生成的完整页面也可能识别玩家，请勿提交。

### 可选扩展

- [蓝叠采集](../observation/touch.md)需要 Android Platform Tools 和已连接的模拟器。先试 20 秒并人工核对按键映射，再采整局。触摸文件的零点与比赛零点不同。
- [资源构建](catalog.md)需要自己有权使用的本地资源。先生成索引，再解析 REP，才能自动匹配赛道。已有旧记录可在准备好地图后运行 `python -m qqfc.recordings.track exports/lap-01` 和 `python -m qqfc.viewer`。
- [协议分析](../recordings/replay.md)、[技巧表](../recordings/skills.md)、[氮气核对](../recordings/nitro.md)中记录的真实场次仅供对照。不同版本、赛车和跑法会改变结果。

## 5. 交给 AI 继续分析

完成第 3 节后，在本地运行第一个转向预测实验。无需 GPU 或机器学习依赖。

```shell
python -m qqfc.training.baseline exports/example-a exports/example-b --out exports/steering.json
```

第一个目录用来训练，第二个目录用来测试。两边各应产生 79 个连续三帧样本。检查 `hold`、`knn` 和 `knn_with_previous` 下的 `accuracy`、`change_hits`、`changes`、`false_changes`。重复运行时改用新输出名或去掉 `--out` 直接看终端。算法、样本限制和实测见[转向预测](../training/training.md#下一快照转向预测)。

要复用网页分析结果，解压两场不同比赛的分析 ZIP，分别传入含有 `summary.json` 和 `frames.csv` 的目录。无需传输原始录像。默认要求两场地图和协议一致，另需自行确认车型、改装、宠物和地图版本是否可比。人工样例只用于检查流程，无法代表真实游戏精度。

先在本机记录提交号、Python 版本、客户端版本、赛道和车辆配置。建议让 AI 只读打开筛选后的文件，可使用下面这段任务说明。

> 阅读 docs/training/training.md、docs/recordings/skills.md 与 docs/recordings/nitro.md。只分析我指定的导出目录，排除 private 及原始录制文件。先检查协议、时间顺序、采样间隔、序号断点和冲线后记录。列出每场能直接观察的按键、技巧标记和效果，区分未采到与未发生。只用当前和过去的车辆状态预测下一快照操作，按整场划分数据，与沿用上一帧动作比较。报告每个标签的样本量、误差、可能泄漏的列和还需要采集的对照数据。给出可复跑的命令和输出文件路径。

## 常见问题

| 现象 | 处理 |
| --- | --- |
| 找不到 `qqfc` | 进入含 `pyproject.toml` 的仓库根目录，确认使用同一个 Python 环境 |
| 端口占用 | 改用 `python -m qqfc.serve --port 8750`，浏览器也使用 8750 |
| 网页无法上传 | 通过 `http://127.0.0.1:端口/#upload` 打开；直接双击 HTML 只能离线查看 |
| 二维码下载失败 | 检查分享图清晰度、依赖和链接有效期。可改用原始单人 REP |
| 没有赛道线或宠物状态 | 先检查地图编号、资源版本和协议覆盖。未匹配到的状态保留为未知 |
| 目录已存在 | 用新名称重新导出，保留旧目录以便比较 |
