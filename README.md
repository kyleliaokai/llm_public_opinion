# 舆情多智能体研判平台 · 原型

设计文档：`docs/superpowers/specs/2026-11-20-yuqing-prototype-design.md`

**这是给开发同事参照的界面原型。** 8 个页面全部可点击浏览；除全球态势页走后端接口外，其余页面的数据都放在 `frontend/src/mock/` 里，不依赖后端。正式系统的接口、Dify 对接与测试由开发同事实现，`backend/` 仅供参考。

| 页面 | 路由 | 数据 |
|---|---|---|
| 全球态势 / 大屏 | `/overview`、`/bigscreen` | 后端接口（声量模拟，舆情、预警真实） |
| 数据接入（含字典管理） | `/ingest` | 真实快照 `mock/snapshot/ingest.json`、`pending.json` |
| 真伪与线索 | `/veracity` | 原文与症状提及率为真实快照；真伪标签、置信度为模拟 |
| 预警预测 | `/warning` | 真实快照 `mock/snapshot/warning.json`（flu_warning 全表） |
| 智能体工作台 | `/agent` | 演示剧本 `mock/agent.ts`，按 Dify 流式事件编排 |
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
/opt/homebrew/bin/python3.12 -m venv .venv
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
