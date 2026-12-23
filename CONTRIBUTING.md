# 贡献指南

## 目录规范

先按功能选目录，再按职责拆文件。新功能的实现、单元测试和说明应当能从同一个主题找到。文档入口见[文档索引](docs/README.md)。

| 主题 | 实现 | 单元测试 | 内容 |
| --- | --- | --- | --- |
| 回放 | `qqfc/recordings/` | `tests/recordings/` | 影子导入、归档、赛道匹配、技巧与事件核对 |
| 榜单 | `qqfc/leaderboard/` | `tests/leaderboard/` | 排名来源、榜单画面、收集进度 |
| 训练 | `qqfc/training/` | `tests/training/` | 数据集、动作标签、训练、评估和车辆响应实验 |
| 观测 | `qqfc/observation/` | `tests/observation/` | 统一车况、回放适配、实时仪表与触控 |
| 资源 | `qqfc/catalog/` | `tests/catalog/` | 配置、赛道、车辆和模型索引 |
| 页面 | `qqfc/web/` | `tests/web/` | 浏览器静态资源和查看器测试 |
| 仓库约定 | 本指南与文档索引 | `tests/project/` | 目录边界、文档链接和旧命令兼容性 |

### 文件放置

- 仓库根目录放项目入口说明、贡献指南、构建和版本管理配置。业务代码进 `qqfc/`，独立环境探针及专用依赖进 `tools/`。工具调用包内实现，识别算法等可复用代码留在包内。
- `qqfc/` 顶层保留包初始化和常用入口 `example`、`replay`、`qr`、`viewer`、`serve`。新增命令直接使用所属子包，如 `python -m qqfc.observation.replay_state --help`。旧路径只由 `_compat/` 转发，项目内部统一导入实际模块。
- Python 文件用 `snake_case.py`。测试用 `test_<主题>.py`，测试子目录带 `__init__.py` 供 unittest 发现。手动浏览器检查保留在 `tests/browser_*.py`。新增功能优先复用已有分组，不按日期、对话轮次或实验编号另建顶层目录。
- 文档按读者任务归入 `docs/` 的子目录，使用小写英文和短横线。示例与说明放在一起。新增文档更新索引，移动文件同步修改相对链接、示例命令、测试路径和 CI。目录调整不改变已有数据格式、协议名和模型版本。
- 例如增加漂移识别时，可在 `qqfc/observation/drift.py` 实现，在 `tests/observation/test_drift.py` 验证，在 `docs/observation/` 记录样本、判断依据与限制。

### 本机数据

| 路径 | 用途 |
| --- | --- |
| `exports/` | 可复用的本机导出、页面、资源和影子库。影子沿用 `影子文件/赛道名 (地图编号)/` |
| `exports/ai/` | 训练、评估和观测报告。新实验按主题放子目录，已被脚本引用的结果保留原路径 |
| `.analysis/` | 本机临时抓图、诊断日志、研究样本与隔离环境。新实验按主题独立存放 |
| `build/`、`dist/`、`*.egg-info/`、`__pycache__/` | 打包及解释器生成物 |

以上目录由 Git 忽略。提交前用 `git diff --cached --stat` 核对范围。真实录像、账号信息、设备截图、模型权重和导出的页面留在本机。

## 开发与验证

1. 使用 Python 3.10 以上版本。新建虚拟环境，执行 `python -m pip install -e ".[dev,qr,catalog]"`。
2. 新协议解析需要注明样本版本、字段依据和未知范围。提交小型人工构造的测试样例，不提交真实用户标识、原始录像、安装包或导出的游戏数据。
3. 运行 `ruff check qqfc tests tools`、`ruff format --check qqfc tests tools`、`python -m unittest discover -v` 和 `python -m qqfc.viewer --demo`。缺少本机样本时，相关集成测试会跳过。
4. 修改网页时，执行 `node --check qqfc/web/app.js`。使用 Prettier 3 格式化 JS 和 CSS。具备完整本地样本时，重新构建页面，安装 Playwright Chromium 或设置 CHROME_PATH 后运行 `python tests/browser_smoke.py`。
5. 提交说明中列出行为变化、重现步骤、测试范围和兼容性风险。检查 Git 暂存区不包含本地资源。

发现可能暴露账号信息的问题时，请先移除敏感数据，使用合成输入描述重现方法。
