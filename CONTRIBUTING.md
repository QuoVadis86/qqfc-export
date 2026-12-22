# 贡献指南

1. 使用 Python 3.10 以上版本。新建虚拟环境，执行 `python -m pip install -e ".[dev,qr,catalog]"`。
2. 新协议解析需要注明样本版本、字段依据和未知范围。提交小型人工构造的测试样例，不提交真实用户标识、原始录像、安装包或导出的游戏数据。
3. 运行 `ruff check qqfc tests`、`ruff format --check qqfc tests`、`python -m unittest discover -v` 和 `python -m qqfc.viewer --demo`。缺少本机样本时，相关集成测试会跳过。
4. 修改网页时，执行 `node --check qqfc/web/app.js`。使用 Prettier 3 格式化 JS 和 CSS。具备完整本地样本时，重新构建页面，安装 Playwright Chromium 或设置 CHROME_PATH 后运行 `python tests/browser_smoke.py`。
5. 提交说明中列出行为变化、重现步骤、测试范围和兼容性风险。检查 Git 暂存区不包含本地资源。

发现可能暴露账号信息的问题时，请先移除敏感数据，使用合成输入描述重现方法。
