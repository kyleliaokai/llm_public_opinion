# Linux 上线与性能验收

本方案使用 MySQL + 本机 DuckDB 统计副本，不需要 Docker。生产速度依赖完整副本、新表结构适配效率、CPU/SSD、并发量和网络。Windows 的实测不能直接作为 Linux 性能承诺；尤其不能把单个病原、近三年的查询当作全部关键词、完整历史查询成绩。

## 当前已验证及限制

2026-12-10 完整副本包含 14,593,253 条真伪分组、252,725,357 条样本、738,988 条声量记录、718,215 条预测记录。最近一次完整构建约 626.53 秒，文件约 571 MB。后台更新按小时发起，变化可见延迟还包含这一轮构建时间。

源预测表使用三个 JSON 数组，历史观测从声量表读取，预警等级按滚动量计算。部署后应按本文验收步骤，分别核对完整历史、全部关键词和并发查询；性能报告属于本地调试产物，不随源码提交。

## 主机和目录

建议先用 4 核、8 GB 内存、本机 SSD 的单机作为低并发验收起点；16 GB 可给后台构建、大响应及系统文件缓存更多空间。这是建议规格，不是已验证的容量保证。副本目录预留至少 10 GB 可用空间，并根据增长监控调整，更新期间需要容纳旧版、新版及临时数据。

应用与 MySQL 尽量在同地域、同内网。实时舆情的判真新闻已纳入本地副本，完整历史每小时更新；它的页面请求不再访问 MySQL。真伪页面其他标签的判定样本仍按页查询 MySQL，公网延迟会影响这些查询及后台同步。DuckDB 文件放服务器本地盘，不要放共享 NFS；后端与构建进程必须共享同一套本地目录和字典库。

模板约定应用在 `/opt/public-opinion`，运行用户为 `publicopinion`。创建账号、目录及赋权应按部署环境执行。应用用户必须能写 SQLite 数据库及其父目录、锁目录、日志目录和副本目录；Nginx 用户需要能读前端 dist。

## 安装和首次构建

使用 Python 3.12 和项目依赖。前端使用满足当前 Vite 版本要求的 Node（可用 Node 24 LTS）及 pnpm，按已有锁文件安装。

```bash
cd /opt/public-opinion
python3.12 -m venv backend/.venv
backend/.venv/bin/python -m pip install -r backend/requirements.txt
cd frontend
pnpm install --frozen-lockfile
pnpm run build
cd ..
```

填写根目录 `.env` 的实际只读 MySQL 连接，保留项目其他业务配置，设置：

```dotenv
QUERY_ENGINE=embedded
SYNC_ENABLED=true
OFFLINE=false
LOCAL_DB_PATH=/opt/public-opinion/backend/local.db
EMBEDDED_DIRECTORY=/opt/public-opinion/backend/analytics-snapshots
```

先以应用用户建立完整副本：

```bash
sudo -u publicopinion /opt/public-opinion/backend/.venv/bin/python /opt/public-opinion/scripts/build_embedded_snapshot.py
```

确认命令成功、`current.json` 已发布、各表行数合理后，再启动服务。完整原始事实和发布记录全部读取；预测表使用有序游标分批遍历全表，不把批量 LIMIT 当作总量截断。不要复制 Windows `.venv` 到 Linux，也不要只复制 manifest 而不复制其引用的文件。推荐在生产重新构建副本。

## 服务和反向代理

按实际目录及账号调整 `public-opinion.service`，安装至 `/etc/systemd/system/`。模板只启动一个 Uvicorn worker，后台小时更新进程随服务启动，不需要再叠加 cron 每小时构建。

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now public-opinion
sudo systemctl status public-opinion
curl --fail http://127.0.0.1:8000/api/health
```

将 `nginx.conf` 放进现有 Nginx 的 http 配置作用域，调整域名、端口和现有 TLS，再执行 `nginx -t` 后 reload。前端由 Nginx 提供构建后的 dist，不运行 Vite 开发服务器。API 不在代理层缓存；JSON 启用 gzip。版本通知 SSE 单独关闭缓冲和压缩、维持长连接，避免发布后页面收不到更新。

当前每个 API 进程最多同时处理两个分析请求，每次引擎最多两线程；DuckDB 引擎预算 512 MB 不包含 Python、Arrow、响应 JSON 或多个进程总内存。增加 Uvicorn worker 会增加同时扫描和内存开销，不能直接假设速度线性增长。

## 必须在生产复测

通过实际 HTTPS 域名执行相同业务查询，记录第一次请求、重复请求、2/4 个并发请求和刷新期间请求。测试两套范围：固定对照 2015-01-01～2026-11-29，以及实际覆盖起点～最新日期。预警必须分别记录单病原默认窗口、单病原全部历史、全部关键词全部历史；这些成绩不能混用。

本轮 Windows 参考：全球态势 API 约 0.1～1.7 秒；接入统计约 0.17 秒；真伪全量约 2.9 秒；2 个并发真伪约 4.6 秒，4 个约 3.9～7.9 秒。因此本版还不是高并发容量认证。

建议验收目标（需要实测通过）：常规统计接口首次请求在 3 秒内、主要页面约 5 秒内可用；全部关键词完整历史须有单独明确的时限和内存预算。超时、HTTP 5xx、缺失数据或只成功读取部分历史均不能算通过。新闻页只展示分页样本，其样本响应耗时不代表全量统计耗时。

检查浏览器 Network 中 `Content-Encoding: gzip` 是否生效、实际传输字节数、接口等待和渲染耗时。压缩只能减少网络开销，无法消除 Python 重复计算；Arrow 或更大机器也不能代替业务适配优化。

## 更新运行与回退

监控 `current.json` 的 source_snapshot_at、published_at、build_seconds、行数及磁盘可用量；后台日志为 local.db 旁的 `logs/local.db/worker.log`。进程健康接口只表示 API 存活，不能证明后台副本新鲜。至少观察一轮生产小时更新成功，并验证发布后页面自动重新查询。

调度器每30秒重新检查快照的实际时间年龄，只有达到一小时才构建；这不会每30秒查询源库。电脑待机恢复或系统时间改变后会重新判断是否到期。构建失败60秒后重试；构建锁被占用30秒后重查。Windows待机期间不能更新，生产主机应保持运行；休眠时间本身若超过副本有效期，恢复后仍需等待一次完整构建成功，不能假装旧数据已更新。

新副本只有完整校验成功才切换；失败保留上一完整版本。源快照超过 75 分钟会标记延迟，但仍可继续查询；缺少副本、校验失败或文件无法打开时，在线请求自动查询 MySQL，后台构建独立进行。源表或字典变化后应更新适配并重建副本。

没有可用完整副本时，四个页面的数据查询先读取本地 SQLite 中的查询结果缓存；未命中才请求 MySQL，成功后保存一小时，重启仍可复用。缓存按数据源、字典版本、数据版本、接口及完整查询参数区分；失败响应不缓存。完整副本就绪后立即优先读副本，不等结果缓存过期。新闻判定样本涉及真、假、存疑，而现有新闻副本只保存真新闻，因此样本仍使用结果缓存与 MySQL，并在完整副本版本变化时重新查询。同步运行状态只缓存 30 秒；事件流不缓存。结果缓存最多 128 条、128 MiB（编码后的有效载荷），单个响应超过 16 MiB 时保留原始完整流式返回但不缓存，防止大查询耗尽本机资源。

回退到 MySQL 直查：设置 `QUERY_ENGINE=mysql` 后重启服务；此时大范围统计可能恢复原有较慢表现。保留最近已验证代码版本和完整副本，避免部署失败后无可用版本。
