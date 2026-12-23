# 蓝叠练习局触摸采集

先打开 QQ 飞车手游的练习场，在仓库根目录运行 `python -m qqfc.observation.touch` 检查设备。开始前松开所有按键，运行 `python -m qqfc.observation.touch --record 20` 做一次 20 秒短测，切回蓝叠操作。依次用鼠标点左转、用映射键点右转、同时按方向和漂移、最后短按小喷和氮气。预留一两秒让松开事件写入，再等自动停止。按 Ctrl+C 可提前结束，但未写入的末尾一批事件可能丢失。正式跑图可把时长改成 180 秒。

默认使用 `adb -s emulator-5554`，可用 `--serial` 指定另一台已连接的蓝叠。只读蓝叠虚拟触屏的多点事件。采集时定期检查安卓前台与屏幕尺寸，检测到离开游戏就停止。请只在练习场使用，期间不要输入聊天或账号信息。原始触点 CSV 存在 `exports/touch/`，不随分析包分享。

用 `slot` 和 `contact` 区分同时按住的触点。每次按住的时长等于对应 `up` 与 `down` 的 `device_us` 差除以 1000，单位为毫秒。`since_first_ms` 以首次采到的触摸为零，仍需与影子比赛时钟对齐。坐标按安卓屏幕尺寸换算，空坐标代表设备未上报该轴。若只有鼠标触摸有记录，映射按键可能绕过此触摸设备，不能把空白当作松键。

时间戳及触点解析依据 [Android getevent](https://source.android.com/docs/core/interaction/input/getevent) 和 [Linux 多点触摸协议](https://docs.kernel.org/input/multi-touch-protocol.html)。
