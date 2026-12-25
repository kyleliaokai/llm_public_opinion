# 舆情多智能体研判平台 · 原型

**这是给开发同事参照的界面原型。** 8 个页面全部可点击浏览；全球态势、大屏、数据接入、真伪与线索的统计及样本、预警预测已接后端接口。潜在早期线索和其他演示功能仍使用模拟数据，Dify 等功能仍为原型演示。

| 页面 | 路由 | 数据 |
|---|---|---|
| 全球态势 / 大屏 | `/overview`、`/bigscreen` | 按配置查询 MySQL 或本地 DuckDB；embedded 模式的实时舆情读取判真新闻副本 |
| 数据接入（含字典管理） | `/ingest` | 结果表状态、后台统计与本地字典接口 |
| 真伪与线索 | `/veracity` | 判定统计、趋势、平台／病原排行、样本及症状聚集接真实接口；潜在早期线索仍为示例 |
| 预警预测 | `/warning` | 声量监测与预测读取 MySQL `public_opinion_volume_warning_daily` |
| 智能体工作台 | `/agent` | 真实 Dify Chatflow（经后端 `/api/agent/*` 中转） |
| 报告中心 / 阅读页 | `/reports`、`/reports/:id` | 模拟 `mock/reports.ts` |
| 支撑资源 | `/resources/knowledge`、`/models`、`/cases` | 模拟；南方 ILI 模型指标来自真实回测 |
| 登录 | `/login` | — |

在线业务查询统一使用 `MYSQL_DATABASE`（当前为 `all_world_virus_prediction`）。旧库 `global_chinese_public_opinion` 的周级流感预警已退出页面、后台定时统计及日期监测；旧 `/api/warning` 接口返回 410，声量预测使用 `/api/warning/volume`。旧库配置只保留用于兼容已有缓存标识，不再执行查询。本地 SQLite 继续存储缓存和字典；上表标为模拟的功能仍使用演示数据。

快照由 `scripts/export_snapshot.py` 从 `backend/local.db` 生成，只含公开舆情标题与统计数字，不含任何凭据。

## 目录

低资源、无 Docker 的完整历史统计可使用每小时 DuckDB 副本模式：先运行 `backend/.venv/Scripts/python.exe scripts/build_embedded_snapshot.py` 完整构建并校验副本，再设置 `QUERY_ENGINE=embedded` 并重启后端。

在 `embedded` 模式下，“实时舆情”也查询本地副本：后台每小时同步国内、海外新闻表中全部 `classification_label='真'` 的记录，覆盖完整历史，按同一源事务校验数量后原子发布。页面继续按日期、地区和病原筛选，取最新 20 条；新版本发布后重新从最新一页读取。该路径不再访问远程 MySQL。旧副本首次升级需先完整构建；没有本地新闻表时明确返回准备中，不把缺失当作零新闻。真伪页面的其他标签样本仍使用其原有查询路径。

```
backend/    FastAPI 后端（只读同步、字典归并、真实声量、接口）
frontend/   Vue 3 前端（A · 精密学术期刊风）
scripts/    build_geo.py：生成合规地图与国家/省份种子
```

## 首次启动

```bash
# 1. 后端依赖
cd backend
/opt/homebrew/bin/python3.12 -m venv .venv   # 没有该路径时可用 `uv venv --python 3.12 .venv`
.venv/bin/pip install -r requirements.txt

# 2. 配置（仓库根目录；.env 不入库）
cp ../.env.example ../.env     # 填写 MYSQL_HOST / PORT / USER / PASSWORD

# 3. 可选：刷新数据接入统计，不复制新闻明细
.venv/bin/python -m app.sync

# 4. 启动后端（独立后台进程自动维护统计）
.venv/bin/uvicorn app.main:app --reload --port 8000

# 5. 前端
cd ../frontend
pnpm install
pnpm dev                       # http://localhost:5173
```

不想连数据库时：`OFFLINE=true .venv/bin/uvicorn app.main:app --port 8000`，后端只读取已有的 `local.db`。

Windows / PyCharm 使用已安装依赖的 Python，在 `backend` 目录执行
`python -m uvicorn app.main:app --host 127.0.0.1 --port 8000` 启动后端。
自动同步需设置 `SYNC_ENABLED=true`、`OFFLINE=false`；PyCharm 环境变量分别填写，值末尾不要留空格。
`SYNC_ENABLED=false` 关闭后台更新，声量和接入统计读取上次缓存，新闻样本和预警仍直接查询；`OFFLINE=true` 关闭远程访问。
embedded 模式完整同步判真新闻供实时舆情筛选；其他判定样本仍按其原有路径查询。预警保留 `RESULT_CACHE_SECONDS=30` 秒短缓存。无需删除原数据库。

### 数据源配置

连接配置统一放在仓库根目录 `.env`，由 `Settings` 读取；不要把密码写进代码或提交到 Git。
PyCharm 运行配置中的同名环境变量会优先于 `.env`，修改后需要重新启动相应进程。

| 配置项 | 含义 |
|---|---|
| `MYSQL_HOST` / `MYSQL_PORT` / `MYSQL_USER` / `MYSQL_PASSWORD` | 四张表共用的 MySQL 服务器连接 |
| `MYSQL_DATABASE` | 声量、国内新闻、海外新闻及声量预测所在数据库 |
| `MYSQL_WARNING_DATABASE` / `MYSQL_WARNING_TABLE` | 仅兼容旧缓存标识，当前页面不查询旧周级预警表 |
| `MYSQL_DAILY_COUNT_TABLE` / `MYSQL_DOMESTIC_TABLE` / `MYSQL_OVERSEAS_TABLE` / `MYSQL_VOLUME_WARNING_TABLE` | 四张业务表的名称，仅填表名，不带库名前缀 |
| `MYSQL_CHARSET` / `MYSQL_CONNECT_TIMEOUT` / `MYSQL_READ_TIMEOUT` | 字符集、连接超时秒数、读取超时秒数 |
| `MYSQL_VERACITY_TABLE` | 全量分类真伪日汇总表，默认 `public_opinion_veracity_daily` |
| `MYSQL_PUBLICATION_TABLE` | 按日发布版本表，默认 `public_opinion_publication_daily` |

### MySQL 真伪统计与缓存

数据接入页原同步记录区域现为“国家声量分析”：国家声量占比饼图与国家声量趋势曲线等宽并排，共用日期筛选。饼图显示前五国家，其余合并为“其他”；曲线默认对比前三国家，点击扇区可查看对应国家或“其他”的每日合计，点击“恢复对比”返回前三国家。

`/api/ingest/country-volume` 按日期、国家对 MySQL 声量表执行 `SUM(opinion_count)`，保留全表计数口径；国家别名归并，未识别名称和未注明国家也保留在总量中。页面固定查询声量表最新日期及前 119 天（共 120 天），不展示日期筛选、查询或刷新按钮。无记录日期保留空值，零值保留为零；离线或查询失败返回错误。查询使用短时缓存，不启动后台任务。全球态势仍使用其病原及地区归并口径，两处总量口径不同。

所有业务数据由入库脚本写入 MySQL，平台只读查询，不读取分类目录或 Parquet。
新增结果表与新闻、声量表同库，由入库脚本创建；平台数据库账号只需查询权限。
入库脚本读取每日完整 `classification.parquet`，在新闻与声量的同一日事务内更新全量真伪汇总和发布版本，失败整日回滚。
真伪数量、比例、来源和病原分布均按全量分类记录统计，包含未分类及地区未知记录；多关键词以完整集合分组，不重复计算总量。新闻表只提供精选样本明细，不作为整体统计的分母。

入库脚本的 `daily` 命令会自动发布汇总。已有分类断点、精选原文和入库状态继续复用，不重新推理。
已有全量分类文件可通过同一脚本的 `mysql-results --classification-dir /path/to/results --start YYYY-MM-DD --end YYYY-MM-DD --write-mysql` 补录汇总；
该命令只读取完整的日分类结果文件，不连接 MongoDB、不加载模型，也不改动新闻和声量。缺失文件、未完成文件、日期不符或分类字段异常时不发布该日汇总；不将缺失文件计为零。
`mysql-results --schema-only --write-mysql` 只创建两个结果表，不补录业务数据。
入库端用 `TARGET_DB_NAME`、`TARGET_VERACITY_TABLE`、`TARGET_PUBLICATION_TABLE` 配置目标，与平台对应配置保持一致。

真伪页面采用按需查询：有效结果缓存命中时复用，否则直接查询 MySQL 已发布的全量汇总，成功后写入内存和 SQLite 结果缓存。缓存有效期由 `RESULT_CACHE_SECONDS` 控制，默认 30 秒；同一进程相同筛选的并发请求共用一次查询。失败不会缓存成空统计，有最近成功结果时明确标记缓存回退。
后台按发布版本增量更新 SQLite 按日缓存仍可用于离线及接入统计，但不再作为在线真伪页面显示数据的前置条件；
每轮默认处理 7 天、并行 2 天，成功且还有待处理日期时自动继续，失败保留旧统计并重试。
数据库与关键词词典变化会重新映射相关汇总，但不影响入库端分类缓存。
旧本地缓存不删除，离线仍可查看最近成功版本；上线后逐日替换为 MySQL 全量分类汇总。发布口径版本为 2，平台不接收旧版精选新闻汇总，不将两种口径混合。
数据接入页展示 MySQL 表及平台缓存同步状态，后台日志仍在数据库同级的 `logs/<数据库文件名>/worker.log`。

在 `backend` 目录可执行一轮缓存同步：

```bash
python -m app.sync.veracity --start 2025-11-05 --end 2025-12-31
```

`OFFLINE=true` 仅查询已有本地缓存，不连接 MySQL；真伪统计优先复用同一筛选的最近成功查询结果，没有时再读取旧的按日缓存。
默认设置 `VERACITY_SYNC_ENABLED=false`，关闭真伪历史自动同步；在线真伪页面继续按需查询 MySQL 并缓存结果，不等待历史补齐。
只有需要预建离线按日统计时，才设置 `OFFLINE=false`、`SYNC_ENABLED=true`、`VERACITY_SYNC_ENABLED=true`。
修改配置后重启后端生效；关闭后数据接入页的真伪历史缓存数量不再自动更新，已有缓存和同步记录保留。
任务间隔、批次数与表名统一由根目录 `.env` 配置，修改后重启后端。

### 真伪研判页面

`/api/veracity/summary` 复用现有日期、病原、国家、省份筛选，在线直接查询 MySQL 已发布汇总；同一条样本命中多个
病原时在总量中只计算一次。病原排行分别统计命中样本，各病原分项不能直接相加。未完成统计的日期
明确提示缺失，不补成零；数据源或字典已变更的旧统计不参与本次结果。没有统计缓存也能按筛选范围立即查询，不触发全历史重算，也不等待后台历史同步。所选日期没有发布记录时返回实际发布范围，页面提供切换到最近已发布 30 天的入口，不自动篡改用户筛选。

判假率、存疑率的分母包含判真、判假、存疑和未分类；走势按日统计，平台按来源字段分组，病原按归并后的关键词分组。数据接入统计 MySQL 全部已发布日期，真伪页统计当前筛选范围，两处数字不必相等。

全球态势在线声量直接查询 MySQL 日声量表，不依赖后台历史同步是否完成，也不读取旧的空日期缓存。原始分组与归并后的查询结果使用 `RESULT_CACHE_SECONDS` 短缓存；失败返回错误，不缓存为零。离线模式继续使用本地历史数据。

真伪查询在 SQL 内按日期、平台和病原组合汇总，仅将汇总结果交给 Python 组装，不再逐条加载所有统计分组。查询过程使用同一只读事务，完成日期与统计结果保持一致。
真伪结果缓存按数据源、字典及筛选隔离，发布变化最迟在缓存有效期结束后可见；在线读取连接超时上限 5 秒、单次 MySQL 读取超时上限 15 秒。声量分组使用进程内有界缓存，相同筛选和发布版本的并发请求共用一次计算；版本变化后重新查询，缓存最长保留 5 分钟、最多 16 项，声量分组缓存合计最多 50000 行，超过上限的单次结果不留存。全球态势的多时间窗口使用每日累计值与日期索引，避免每个窗口重新遍历全部分组。缓存不改变日期、病原、地区或国家／省份统计口径，不新增本地数据库文件。

`/api/veracity/samples` 使用同一组筛选参数，另支持 `label`、`size`（1～100）和 `cursor`。
按年份、国内／海外、日期格式及发布时间分段读取，每次最多 8 次范围查询、读取 1000 条候选，
只返回一页匹配样本；年份范围分开构造，避免混用横杠／斜杠日期时扩大索引扫描区间。
返回 `next_cursor` 时可继续，达到候选上限时即使本批为空也不代表全部无匹配数据。
判定样本页面自动续查空批次，找到样本或游标耗尽后才结束加载，不将空扫描批次显示成一页。
切换筛选或离开页面后旧扫描不再继续；跨很多空年份时加载会较慢，但不取消后端单请求限量。
不执行远程全表 COUNT，不复制全部正文；游标仅在同一筛选、字典版本及每页条数下有效。
同时间同标识的重复记录使用组内偏移续读，并设置重复数上限；这不是任意页码的深 OFFSET 分页。
实时源表在翻页期间变更仍可能使样本重复或遗漏，不承诺跨请求数据库快照。

本期判定、走势、平台／病原排行和样本列表已使用接口；模型版本、阈值、依据及核验信息缺失时
不再生成模拟内容，分数为空或无效显示缺失。上方统计来自 MySQL 已发布全量分类汇总，样本列表来自 MySQL 新闻表，
两者不是同一总体；样本按钮不再混用分类统计数量，也不对亿级新闻表执行全表 COUNT。
“潜在早期线索”保持原版示例，页面 CSS 未调整。

症状聚集通过 `/api/veracity/symptoms` 读取声量表的本地按日汇总。52 个症状按 keyword 匹配，按省份、症状累加 `opinion_count`，显示症状数量，不显示提及率，不使用 Parquet 判真数作分母。
时间、国家和省份沿用公共筛选，地区选国内、病原选“全部”。图内滚轮可查看其余症状。

所选范围内按已有数据展示，不要求全部日期完成统计，也不要求每个症状每天都有记录。
完全没有记录的症状留空，明确的零计数显示 0；负数计数按无效值处理。不要求症状计数小于判真样本数，也不依赖真伪统计完成情况。

修改后重启后端，刷新前端。查看 2015 年数据时选择自定义日期或“全部”；公共筛选栏的“全部”
起点来自结果表覆盖日期。`OFFLINE=true` 时仍可查本地统计，但远程样本
接口返回明确的不可用提示，不回退到模拟数据。

## 数据接入监控

数据接入页通过 `/api/ingest/status?log_limit=20` 读取结果表状态和本地监控记录。
各表总行数由独立后台任务执行精确 `COUNT(*)`，页面读取保存的结果和每张表的统计时间，不再显示估计总数。
声量表显示记录行数，不是声量之和；尚未完成首次计数时显示“—”，计数失败保留上次成功结果和时间。
新闻日期范围通过索引读取；来源、地域覆盖及发布日期分布由后台按最近 120 天聚合后保存。
页面请求不遍历 Parquet、不搬运新闻正文；后台统计失败时保留上一份分布快照。

在线真伪样本数按需读取 MySQL 发布表的 `SUM(sample_count)`、完成天数、日期范围和更新时间，并使用短缓存，不读取亿级明细、不依赖历史同步。离线才展示本地 `veracity_day_state` 缓存。
同步记录分别显示数据库任务和真伪汇总任务，包含运行中、成功、失败、跳过及分批处理进度。
本地 `ingest_job` 每类任务保留最近 100 条记录，接口最多返回 50 条；不向页面返回密码或原始异常。
超过五分钟没有心跳显示“状态待确认”，不直接断言任务已失败。新数据源不会复用旧源的监控统计。

业务日期与同步时间分别展示：补录 2015 年的数据不会仅因日期较早被判定为同步异常。
上游采集程序不受本系统监控，不显示虚构的正常状态。页面通过 SSE 接收本地发布变化，按 1 分钟合并刷新；不可用时退回轮询，离开页面停止订阅。
`INGEST_REFRESH_SECONDS` 不再控制当前页面刷新节奏；后台同步仍由 `SYNC_ENABLED`、`OFFLINE` 及原有同步间隔配置控制。
真伪自动同步同时需要 `VERACITY_SYNC_ENABLED=true`。页面刷新不等于立即执行远程同步。

升级后重启后端，保持 `SYNC_ENABLED=true`、`OFFLINE=false`；初次按天缓存会分批建立，已完成日期立即可查。
新闻、声量的日期范围通过索引查询，历史日期轮巡重算，补录、修改及删除会在对应日期复查时更新。
新闻分布保存各新闻表最近 120 天的按天分组，不保存正文。声量保存按天、关键词和地区分组，页面使用本地 SQL 聚合。
预警表仍直接查询，不进入按天缓存流程。

本地分区升级前先停止旧后端及其同步进程，再启动新版本；启动时自动创建新增缓存表，不删除旧数据。声量分区逐日迁移为结构化字段，迁移完成前仍读取旧缓存，完成后切换为结构化查询，避免同一天重复计数。已有缓存的历史日期优先在本地迁移，最近两天仍从数据源刷新；缺失日期从数据源补齐，每轮受 `RESULT_SYNC_MAX_DAYS` 限制。
每个日期先分批暂存，全部成功后在同一事务内发布数据、完成状态与版本；失败或中断保留该日期上一份结果。原始分组 JSON 暂时保留，用于兼容查询及字典变更后的本地重建。
数据接入页主要展示数量、更新时间和同步记录；真伪模型判定在线展示 MySQL 已发布全量分类累计样本数，声量预测展示后台发布的地区／关键词／起点分组行数。两者按需读取发布元数据，旧同步记录仅保留为历史。`/api/ingest/versions` 返回本地声量等分区完成情况及发布版本，不触发远程计算。版本表示本地成功发布次数，不是上游数据版本，也不代表多个业务接口共享同一快照；删除同步日志不会清除发布版本。

| 配置 | 默认值 | 用途 |
|---|---|---|
| `RESULT_SYNC_MAX_DAYS` | 7 | 每轮每张大表处理的日期数，优先最近两天，补齐缺失日期并轮巡旧日期 |
| `RESULT_BATCH_SIZE` | 1000 | 每批读取和写入的分组行数 |
| `RESULT_STRUCTURED_ENABLED` | true | 声量优先读取已发布的结构化分区；设为 false 并重启可回退 JSON 查询，不删除缓存 |
| `RESULT_COUNT_INTERVAL_MINUTES` | 360 | 精确总数刷新间隔；计数可能耗时，不在页面请求中执行 |
| `RESULT_COUNT_TIMEOUT_SECONDS` | 120 | 单表计数的客户端读取超时；超时保留旧值，不代表服务端查询已被强制取消 |

`SYNC_INTERVAL_MINUTES=60` 为追平后的复查间隔；还有缺失日期且本轮成功时，1 秒后继续下一批。
历史修改在轮巡到对应日期时生效，不依赖最大业务日期判断整张表是否更新。
`/api/ingest/dictionaries?limit=100` 返回实际字典和最近成功同步的待归并词，最多允许 500 项。
待归并词随声量分区按批生成、同事务发布，后台监控不再逐行读取全部历史声量 JSON。按日期保存贡献，重跑替换而非累加；出现次数仍按未匹配的分组记录计数，不是舆情文本条数。
升级后，已有声量缓存按原日期预算在本地补齐待归并词贡献，不额外全量读取远程历史。字典更新也逐日重建；重建前保留该日期已发布结果。字典页显示当前规则完成天数，未补齐时不能把列表为空当作全部匹配。`pending_coverage` 在无历史分区元数据的兼容路径中为 null。
字典管理当前只读，归并、忽略、新增按钮禁用，不再显示虚假的操作成功提示；症状词仅为预留规则。

前端通过 `/api/ingest/events` 订阅 SSE，同一浏览器标签页共用一个连接；后端每 15 秒发送心跳。通知包含数据源身份、三张结果表版本、真伪统计版本及同步任务状态，后端共享状态快照缓存 1 秒，不在通知请求中计算远程数据。
页面将变化通知按 60 秒合并，再刷新相关模块；数据源身份变化立即重置。SSE 不可用时改用 `/api/ingest/publications`，正常间隔 60 秒，失败退避至 120／240 秒，请求 10 秒超时取消。页面隐藏或没有订阅者时暂停，演示或非活动模块不订阅。
订阅范围包括概览／大屏的声量指标、地图、趋势、病原分布、突增，数据接入、真伪汇总及已打开的症状模块。自动刷新保留已展示结果，失败不清空旧数据；切换筛选时不保留旧范围数据，请求期间收到的新刷新会排队合并。
新闻动态、真伪样本列表及预警页面按各自订阅的数据版本变化重新查询，不固定每分钟轮询业务数据。实时舆情本地副本发布后从最新一页读取，保留用户筛选；轮播仅滚动已加载记录。版本通知连接及断线回退机制继续工作，后台完整更新与前端轮播频率相互独立。
本功能不修改远程服务器，不运行上游采集、真伪或预测模型，也没有完成亿级全链路压测。

## 智能体工作台（Dify）

`/agent` 通过后端 `/api/agent/*` 接口接入真实 Dify Chatflow，浏览器不会接触 Dify 地址和密钥。以下配置写在仓库根目录 `.env`（不入库，模板见 `.env.example`）：

| 配置项 | 含义 | 默认值 |
|---|---|---|
| `DIFY_BASE_URL` | Dify Chatflow 的接口地址（带 `/v1`）。和 `DIFY_API_KEY` 任一未配置时，`/api/agent/*` 返回 503「未配置 Dify」 | 空 |
| `DIFY_API_KEY` | Dify 应用密钥，仅后端使用 | 空 |
| `DIFY_USER` | 调用 Dify 时使用的统一用户标识，所有专家共用同一份对话历史 | `yuqing-platform` |
| `AGENT_DB_PATH` | 执行过程存储文件（SQLite） | `backend/agent.db` |
| `AGENT_ACCESS_CODE` | 访问码。留空表示不校验，只适合本机开发；外网部署必须设置。修改并重启后端后，之前发出的访问凭证全部失效，专家需要输入新访问码 | 空 |
| `AGENT_SESSION_SECRET` | 访问凭证的签名密钥；外网部署必须设置。留空时每次启动随机生成，后端重启后专家需要重新输入访问码 | 空 |

`backend/agent.db` 是本地 SQLite，保存每次运行的执行过程（右栏「执行过程」），以及每个对话的第一条问题（Dify 还没起名时用作左栏的对话名）。对话列表和消息本身存在 Dify 里，不在这个文件中。左栏可以删除对话：所有专家共用同一份对话记录，任何拿到访问码的人删除后，所有人都看不到，且无法恢复。它不入库；删除后所有执行过程记录随之丢失：历史回答的右栏显示没有执行过程记录，已停止或失败的历史回答也不再标注。

### 外网部署要求

- 必须走 HTTPS。
- 必须设置 `AGENT_ACCESS_CODE` 和 `AGENT_SESSION_SECRET`。访问码要用足够长的随机串（例如 `openssl rand -base64 24` 的输出）：输错锁定是按 IP 计的，换 IP 就能继续尝试，只能靠访问码本身足够难猜。
- 后端只运行一个 uvicorn 进程（不要加 `--workers`）：登录限流计数、文件链接缓存和留空时随机生成的签名密钥都只存在于单个进程的内存里。
- 反向代理对 `/api/agent/chat` 设置 `proxy_buffering off`（否则流式输出会被攒到最后），读超时不少于 300 秒。
- Dify 侧 `FILES_URL`（Dify 生成文件签名链接用的地址）的协议、主机和端口必须与 `DIFY_BASE_URL` 一致，否则回答里的图片和文件链接不会被改写成本系统的下载地址，下载会返回 404。
- 登录限流按 `X-Forwarded-For` **最右侧**一段计数，因此：后端前面必须有且仅有一层反向代理；该代理要把客户端 IP 追加到 `X-Forwarded-For`，并设置 `X-Forwarded-Proto`；后端端口不得直接对外暴露，否则调用方可伪造该头绕过限流。

Nginx 示例（域名、证书、端口均为占位）：

```nginx
server {
    listen 443 ssl;
    server_name your-domain.example;
    # 证书路径为占位，换成实际签发的证书和私钥
    ssl_certificate     /path/to/your-domain.example.fullchain.pem;
    ssl_certificate_key /path/to/your-domain.example.key.pem;

    location /api/agent/chat {
        proxy_pass http://127.0.0.1:8000;
        proxy_buffering off;
        proxy_read_timeout 300s;
        proxy_set_header X-Forwarded-For   $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
    location /api/ {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header X-Forwarded-For   $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

## 数据来源与「真实 / 模拟」角标

每个接口都返回 `meta.source`，前端按它自动显示角标。

| 模块 | 来源 |
|---|---|
| 实时舆情、病原标签 | 真实：`public_opinion_domestic` / `public_opinion_overseas`（每日判真样本） |
| 预警事件 | 真实：`public_opinion_volume_warning_daily` 中已发布预测的2级及以上记录 |
| 全球/各省声量、趋势、突增 | 真实：`public_opinion_daily_count` 的 `opinion_count`，源表为空时返回零，不回退模拟数据 |

新闻和预警在线查询；声量读取后台按天缓存。本地保留字典、分类汇总、精确计数和接入监控统计。
新闻仍按 `domestic / overseas` 分类。概览预警按所选地区、病原和日期读取声量预测结果。

### 声量监测与预测入表

当前 `/warning` 展示声量监测与预测，调用 `/api/warning/volume`；预测由外部后台入库脚本生成，平台只读 MySQL，按相同筛选使用内存和 SQLite 结果缓存（`RESULT_CACHE_SECONDS`，默认 30 秒）。打开页面、修改筛选或点击刷新才查询，不再每分钟轮询或在页面请求中计算预测。概览预警也读取同一张结果表。

声量预测使用结果表 `public_opinion_volume_warning_daily`，与声量表同库。表中包含8个字段：`origin_date`、`country_code`、`province_code`、`keyword`、`generated_at`、`forecast_date`、`forecast_value`、`forecast_warning_grade`。后三个字段为一一对应的 JSON 数组，保存未来14天预测；历史不足时三个数组均为空。历史声量从声量表读取，历史等级按当前 MEM 阈值回算。平台表名由 `MYSQL_VOLUME_WARNING_TABLE` 配置；入库端对应 `TARGET_VOLUME_WARNING_TABLE`，数据库沿用 `TARGET_DB_NAME`。

只需上传更新后的 `舆情文本真伪筛选和声量入库.py`。声量预测算法、地区和关键词字典均内嵌在该文件，运行时在内存加载，不读取旁边的模块或 JSON 文件，不生成额外部署文件。服务器仍使用原脚本所需的 Python 环境，声量预测依赖 `numpy` 和 `PyMySQL`。生成单文件版本：

```powershell
backend\.venv\Scripts\python.exe scripts/install_volume_warning.py --prepare "C:\路径\舆情文本真伪筛选和声量入库.py"
# 检查 .volume-warning-stage 中的单个脚本后安装；自动备份原脚本，校验文件未被其他操作修改。
backend\.venv\Scripts\python.exe scripts/install_volume_warning.py --install
```

服务器运行原脚本的 `daily/run/all/publish --write-mysql` 后，会接着发布相应日期的声量预测。所选日期每次重新计算并事务替换，不累加、不写预测发布记录；失败保留已提交日数据及之前预测，任务返回失败，重跑复用日分类断点。不需要重新分类或查询 MongoDB 来补预测：

`run --start/--end` 是本次日数据处理及预测起点范围，不是训练历史范围。即使只处理一天，预测仍自动读取 MySQL 中该起点之前最多 11 年的已发布日声量。后于起点的数据不用于该起点的预测；同一数据源下分段运行、逐日运行与一次处理相同范围的结果一致。`daily --write-mysql` 按北京时间处理昨天和断点中未完成日期，预测写入成功后才推进每日断点；预测失败后重跑会再次完成预测，不跳过失败日期。

每个地区／关键词需至少14个连续完整日观测才生成未来14天数值预测。完整发布日没有该地区／关键词的声量记录时按0计算，声量表仍不写入零值；未完整发布的日期保留为空缺。MEM 历史季节不足时使用已有数据估计阈值，有观测的日期均可分级。历史不足时保留结果行并写入空预测数组，满足条件后自动生成。原真伪分类仍使用服务器已配置的分类模型和依赖。

```bash
# 只建新表（不生成预测）
python 舆情文本真伪筛选和声量入库.py volume-warning --schema-only --write-mysql
# 从已发布 MySQL 日声量预览；读数据库，不写结果
python 舆情文本真伪筛选和声量入库.py volume-warning --start 2025-10-06 --end 2025-11-04
# 按天事务发布，重复执行不累加
python 舆情文本真伪筛选和声量入库.py volume-warning --start 2025-10-06 --end 2025-11-04 --write-mysql
```

起点须为北京时间昨天及以前，且所选各日已在上游日数据表 `public_opinion_publication_daily` 完整发布（版本 2）。该上游表继续用于判断输入是否完整，与已移除的预测发布记录无关。默认读取所选起点之前最多 11 年的已发布声量分组以复用 MEM 训练季节；初次补算建议分段运行。历史声量修订后，应重新运行受影响的后续预测起点范围。输入版本仅在本次计算内核对，避免读取期间上游数据变化，不另行落表。

每个起点全部地区、关键词结果在一个事务中替换，失败回滚，不清空其他日期，不修改原周级流感预警表。页面显示每日历史声量与历史等级，并将各历史起点的次日预测连成预测历史曲线；未来预测使用查询截止日对应批次，展示截止日之后的预测点。查询当天时使用昨天批次。离线或数据库异常时，仅可回退到同筛选最近成功的查询缓存并明确提示；新表不存在时提示后台先发布。

声量按日期、病原、国家和省份归并，查询保留原始 `scope`、关键词和地名，不把 `scope` 当作新闻分类。
同日同病原同国家同时存在国家总量和省级明细时，国家查询使用国家总量，不与省份相加；省级查询只使用省级明细。
没有国家总量时才汇总省级明细，不会将国家总量摊到省份。缺失日期补零。
空关键词、多个不同病原的组合关键词及未归并的病原/国家/省份不参与声量统计，避免把总量重复分配；原始有效行仍保留。
以上查询口径需在声量表有实际数据后核对；`daily_count_rows` 表示源表读取行数，不代表声量总和。

只读保护：所有发往 RDS 的 SQL 都要先经过 `app/core/readonly.py`，只放行 `SELECT/SHOW/DESCRIBE`。

## 病原 / 国家字典

- 初始数据：`backend/seeds/pathogens.yaml`（20 种）、`countries.json`、`provinces.json`。仅在首次建库时导入。
- 同步时遇到字典里没有的关键词或地名，会写入 `alias_pending`（待归并队列）。字典管理界面在 M2 交付。
- 修改 `pathogens.yaml` 后，要让它生效，需删除 `backend/local.db` 再重新同步。

## 地图合规

`scripts/build_geo.py` 使用 **Natural Earth 中国视角（`ne_10m_admin_0_countries_chn`）** 生成世界点阵：台湾、藏南、阿克赛钦都属于中国，港澳并入中国。中国省级地图使用阿里云 DataV 数据（含南海九段线）。请勿替换为默认事实边界的数据。

```bash
/opt/homebrew/bin/python3.12 -I scripts/build_geo.py   # 重新生成（下载缓存到 scripts/.cache/）
```

## 测试

```bash
cd backend  && .venv/bin/pytest -q          # 后端单元/接口测试（不连 RDS）
cd frontend && pnpm test                     # 前端单元测试
cd frontend && pnpm e2e                      # 端到端（需要已有 backend/local.db）
```
