# 舆情多智能体研判平台 · 原型

设计文档：`docs/superpowers/specs/2026-11-20-yuqing-prototype-design.md`

**这是给开发同事参照的界面原型。** 8 个页面全部可点击浏览；除全球态势页走后端接口外，其余页面的数据都放在 `frontend/src/mock/` 里，不依赖后端。正式系统的接口、Dify 对接与测试由开发同事实现，`backend/` 仅供参考。

| 页面 | 路由 | 数据 |
|---|---|---|
| 全球态势 / 大屏 | `/overview`、`/bigscreen` | 后端接口（声量模拟，舆情、预警真实） |
| 数据接入（含字典管理） | `/ingest` | 真实快照 `mock/snapshot/ingest.json`、`pending.json` |
| 真伪与线索 | `/veracity` | 原文与症状提及率为真实快照；真伪标签、置信度为模拟 |
| 预警预测 | `/warning` | 真实快照 `mock/snapshot/warning.json`（flu_warning 全表） |
| 智能体工作台 | `/agent` | 真实 Dify Chatflow（经后端 `/api/agent/*` 中转） |
| 报告中心 / 阅读页 | `/reports`、`/reports/:id` | 模拟 `mock/reports.ts` |
| 支撑资源 | `/resources/knowledge`、`/models`、`/cases` | 模拟；南方 ILI 模型指标来自真实回测 |
| 登录 | `/login` | — |

快照由 `scripts/export_snapshot.py` 从 `backend/local.db` 生成，只含公开舆情标题与统计数字，不含任何凭据。

## 目录

```
backend/    FastAPI 后端（只读同步、字典归并、模拟声量、接口）
frontend/   Vue 3 前端（A · 精密学术期刊风）
scripts/    build_geo.py：生成合规地图与国家/省份种子
docs/       设计文档与实施计划
```

## 首次启动

```bash
# 1. 后端依赖
cd backend
/opt/homebrew/bin/python3.12 -m venv .venv   # 没有该路径时可用 `uv venv --python 3.12 .venv`
.venv/bin/pip install -r requirements.txt

# 2. 配置（仓库根目录；.env 不入库）
cp ../.env.example ../.env     # 填写 MYSQL_HOST / PORT / USER / PASSWORD

# 3. 从 RDS 只读同步到本地缓存 backend/local.db（约 40 秒）
.venv/bin/python -m app.sync

# 4. 启动后端（默认每 60 分钟自动同步一次）
.venv/bin/uvicorn app.main:app --reload --port 8000

# 5. 前端
cd ../frontend
pnpm install
pnpm dev                       # http://localhost:5173
```

不想连数据库时：`SYNC_ENABLED=false .venv/bin/uvicorn app.main:app --port 8000`，后端只读取已有的 `local.db`。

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
| 预警事件 | 真实：`public_opinion_flu_warning`（`is_current=1`） |
| 全球/各省声量、趋势、突增 | 模拟：`public_opinion_daily_count` 目前为空。模拟数据按字典里的病原和国家生成，并在真实样本出现峰值的地区和时段上同步抬高 |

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
