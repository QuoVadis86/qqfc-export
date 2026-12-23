# 赛道记录榜和本地影子的对应关系

本机在 2026-12-23 核对了「排行 → 赛道记录 → 极速之巅 → 全国排行+」和天工水城的临时录像。包内版本为 1.59.0.56365。本次查看了 ARM64 默认实现、类型元数据、配置和本地录像。热更新可能改变行为。没有读取线上榜单响应，客户端内部方法无法在 Python 项目中直接调用。

## 全国榜的采集范围

本项目这轮仅收「全国排行+」。只把已核对的全国榜快照纳入排名分析。全区榜、好友榜和无法判定榜别的导入记录不混入其中。QQ 和微信分开统计。全国榜序号未核实的录像只作候选保留。

## 批量工具

从项目根目录运行 `python -m qqfc.leaderboard.top100 --help`。按地图、QQ 或微信渠道和日期保存进度。默认取当天 QQ 全国榜第 1 到 100 名。支持 `--start 10 --end 20` 缩小范围，微信用 `--channel wechat`。按 Ctrl+C 可停止，重新运行相同命令会核对本地文件后跳过已成功的记录。同一地图、日期和渠道只运行一个采集进程，采集中可能发生榜单变化。

### 优先使用直接下载

需要已获得的全国榜清单。查榜的客户端实现通过游戏网络模块提交榜单消息，本次未找到可以只用地图 ID 查询全国榜的公开 HTTP 服务。下列命令读取给定来源，不请求游戏内排名接口，也不操作模拟器。

```powershell
python -m qqfc.leaderboard.top100 206 --list exports/input/national.csv
python -m qqfc.leaderboard.top100 天工水城 --list exports/input/national.json --channel qq
```

`--list` 也接受已授权的 HTTPS 清单地址。工具只读取一次清单，输入须包含目标名次，需事先合并分页。支持 UTF-8 CSV、JSON 数组或含 `records` 数组的 JSON 对象。以下是文件格式示意，空地址会记录失败。此格式由本项目定义。

```csv
board,channel,observed_on,map_id,rank,score_ms,RecordUrl
national_plus,qq,2026-12-23,206,10,79460,
```

- 只读取 `board=national_plus`。渠道、日期未提供时使用命令行设置，须核实输入属于同一榜单和日期。日期为历史快照时指定 `--day 2026-12-23`。
- `rank` 可以写为 `Rank` 或 `observed_rank`，`score_ms` 可以写为毫秒单位的 `FinishTime`。同分的两名车手分别保留。可选 `player_uid` 用于校验车手。候选名次不计入。
- `RecordUrl` 接受本项目已识别的 QQ 游戏中心分享链接或腾讯云 `RenewableRecord-…rep` 分享地址。使用 HTTPS 逐条下载，不跟随重定向。实测过官方二维码还原的地址，尚未核实当前全国榜下发的原始链接格式、有效期或访问条件。其他格式会报错，不猜测链接。
- 如有本地已导入的 REP，可提供 `run` 列，值为原始文件的 SHA-256。工具优先复用该文件。缺少名次、名次重复、地图或成绩不符、同份录像对应不同名次时，不会将冲突行计为成功。

### 备用的模拟器点播

需要已授权的 ADB、16:9 横屏、本地赛道名称表和可使用免费回放的游戏界面。使用 Python 3.10 和蓝叠 3840×2160 实测。安装可选依赖后，在模拟器中打开「赛道记录 → 极速之巅 → 全国排行+」，选定赛道。以下命令先预览，再试一个名次。

```powershell
python -m pip install -e ".[rank-player]"
python -m qqfc.leaderboard.top100 206 --preview
python -m qqfc.leaderboard.top100 206 --play --start 32 --end 32
```

去掉名次限制可尝试整榜。多个设备时显式加 `--serial emulator-5554`。仅 `--play` 会滚动和点击。运行时请勿同时操作模拟器。工具核对地图、全国标签、相邻名次、成绩、回放按钮和确认框文字。优先用新出现的 REP 匹配，缓存已存在时要求车手名和成绩唯一对应。识别失败、失去前台或意外弹窗会停止或留待复核。每次回到榜首后可能需要多次滚动，完整 100 条的真实运行耗时和成功率尚未验证。

### 结果

按 `exports/national/<渠道>/<地图ID>/<日期>/` 保存 `progress.json` 和 `summary.json`，分别列出每一名的状态及缺少的名次。成功记录中的 `run` 对应 `exports/uploads/<run>/private/original.rep`。重新加载本地回放页即可查看。输入清单、录像和进度仅保存在本机，建议将输入放在被 Git 忽略的 `exports/input/`。

### 2026-12-23 本机验证

| 核对项 | 结果 |
| --- | --- |
| 已有官方分享图的 HTTPS 直连 | 下载 68,423 字节，与本地同一份天工水城录像逐字节一致。该样本没有用来认定榜单名次。 |
| 天工水城全国榜 | 从既有清单复用 7 条确认记录。另试播第 10、32 名，各新增 1 份 REP，第 32 名由备用工具自动完成。合计 9 个已核实名次。 |
| 合成数据 | 用 100 份合成回放替代网络响应，连续跑两遍同一清单，首次请求 100 次，第二次 0 次。此测试仅验证本地批处理与续跑。 |

## 从榜单记录到回放

下列编号对应本机核对报告 `exports/ai/leaderboard/client-flow.json`。报告只记录静态检查结果和样本汇总，不包含下载地址、账号或客户端文件。

1. **选图和翻页（L1、L2）**　`OnMapSelected` 会调用 `RankListMdl.GetRankData`。该方法既有本地缓存读取，也有请求新数据的分支。初始化榜单行时，`OnInitializeItem` 用 `NeedShowNextPageData` 判断是否需要继续加载。下一页使用当前页码加一。回调处理列表时，`SetNoMoreRankData` 对少于 30 条的列表设置结束标志。若实际恰好有 100 条且每页填满，预期为 30、30、30、10 条，未在线实测。
2. **组装榜单行（L3）**　`OnNetResGetRankListData` 创建各行的数据对象，再调用该类型的转换方法。针对极速之巅，`NationalKingRankData.ConvertToClientData` 在有对应扩展数据时读取 `szRecordUrl`，通过 `NString.Byte2String` 转为字符串，写入该行的 `RecordUrl`。该方法也写入成绩、车和宠物字段。
3. **点击回放（L4）**　`OnClickReplay` 读取选中行的 `RankData`，对极速之巅类型直接取 `RecordUrl`。空字符串或空引用会提前返回，有值时进入 `ReplaySupremacyRecord`。确认框回调使用已保存的 URL 调用 `PlayRecord`。在这个点击分支中，未见必须先按名次另查地址的步骤。
4. **本地复用或下载（L5、L6）**　场景就绪且地址有效时，`NationalKingTrackChallengeSystem.PlayBackRecord` 先通过 `GetSummaryInfo` 查录像摘要。此处选择按 `InstID` 查找的重载。命中时转入 `StartReplay`。未命中时交给 `IRecordMgr.DownloadRecord`，下载成功回调调用 `AddMatchVideo`。录像管理器有写文件分支，成功路径再进入回放。重复播放的判断来自静态分析，未通过第二次实际播放测量网络流量。
5. **本机文件（L7）**　8 份临时录像的比赛实例号各不相同，录像标记也各不相同。逐场比较，实例号与录像标记相等的有 0 份。记录关联应区分榜单名次、比赛实例号、录像标记和本地文件摘要。

这些证据能说明地址怎样进入客户端的回放逻辑。它们不能证明线上每行都带有效地址、地址能脱离游戏使用，或存在向第三方开放的批量查询服务。

## 怎样识别目标列表

| 环节 | 本地可核对的声明 | 用途和限制 |
| --- | --- | --- |
| 选赛道和榜别 | `RankUISystem.OnMapSelected`、`GetMapRankListRankID(rankSubType)`、`GetRankListParam(rankType, rankSubType, regionType)` | 包内 `RankTypeConfig` 的赛道排行配置包含好友、极速之巅子项。对应 `EnmRankSubType` 中的 `ERST_NATIONAL_KING_ALL_ZONE` 和 `ERST_NATIONAL_KING_SELF_ZONE` 分别区分全国和全区。 |
| 选页 | `RankListMdl.GetRankData(rankKey, pageIndex, callback, bForceReqServer)` | `RankTypeKey` 声明了榜别、榜 ID、地区、周期和附加参数。不能只用地图 ID 标识一个榜。 |
| 收到记录 | `RankListDataSystem.OnGetRankData(rankKey, list, selfRankData)`、`UpdateRankDataList(list)` | `RankListDataModel.mRankDataList` 和 `SelfRankData` 分开存放。不要把自己的固定行算作另一条排名。 |
| 继续加载 | `NeedShowNextPageData(index)`、`UpdatePageIndex(list)`、`mNoMoreRankData` | 默认实现按 30 条判断分页结束。线上每页条数和实际返回总数仍需核对。 |
| 车手和成绩 | `RankDataBase` 中有 `Rank`、`PlayerUID`。展示层 `NationalKingRankData` 中有 `FinishTime`、`VehicleID`、`PetID` 和 `RecordUrl` | 类型有地址字段，无法证明每一行都带非空、有效或可供外部下载的链接。 |
| 回放 | `RankListDataModel.GetSupremacyRecordUrl(mapId, order, playerUid)`、`RankListDataSystem.OnResGetSupremacyRecordUrl(mapId, order, playerUid, recordUrl)` | 存在按地图、名次和玩家区分的地址缓存。其实际使用分支待核实。 |

另有 `NationalKingTrackChallengeModel.GetRankDataList(isZoneRank)` 和挑战界面使用的 `NationalRankDict`、`ZoneRankDict`。同一安装包还保留了 `SupremacyRankItem` 等类型。仅凭类型名不能认定某个界面必经某条网络路径。

包内玩法说明写明每张图全国前 100 上榜，QQ 和微信分开。应按当季开放赛道、渠道、区服、榜别及采集时间分组。本地地图资源数量不能代表当季榜单数。包内赛季表和地图分组映射覆盖范围不同，当前设备另有更新后的分组文件，未据此推算可用赛道总数。

## 与 REP 对照

- 模拟器外部应用目录下的 `files/TempMatchVideos` 保存临时录像，`files/MatchVideos` 放本地已保存录像。观察到的文件名为 `<map_id>_<video_mark>.rep`。原始录像和玩家身份留在本机。
- [解析器](../../qqfc/replay.py) 的 `read_header` 读取单场 `MatchVideoPlayerInfo.bRank`。本次播放前后，临时文件从 7 增至 8，新增文件的车手名和 79.420 秒成绩对应当时的第 9 名，单场名次为 1。第 8 名也跑了 79.420 秒。按成绩去重会丢失一场。
- 有榜单数据时保留实际名次、地图、榜别和快照时间，再用可核对的车手标识和成绩匹配录像。改名、重名、行被遮挡、榜单刷新和同分需要单独检查。没有证据时将榜单名次留空，禁止从文件顺序、成绩排序或单场名次补填。
- [本地服务](../../qqfc/serve.py) 的 `GET /api/runs` 通过 [history](../../qqfc/recordings/imports.py) 返回本机导入历史。[分享图下载](../../qqfc/qr.py) 从用户提供的二维码获取单份回放。二者都没有查询游戏实时榜单的功能。

## 核对依据

1. APK 内 `assets/IFS/ExtraFiles/global-metadata.dat` 的类型、字段、参数名和常量。该样本的 SHA-256 为 `276516f90e777886a7680d2213006261db16ff247f12caad280ee43cc955967f`。本版本类型索引含 66000、66003、66004、66021、66030、66098、66119。静态声明不包括方法体。
2. 同版本资源中的 `RankTypeConfig`、`NationalKingSeasonCfg`、`NationalKingMapCfg`、`NationalKingMapGroupCfg` 和玩法说明。仅核对包内资源。
3. 天工水城全国榜可见行、播放前后新增文件、解包头和本地导入摘要。尚未验证全榜导出能力或不同赛道的录像覆盖率。
