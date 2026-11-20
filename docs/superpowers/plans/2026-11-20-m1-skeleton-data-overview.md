# M1：项目骨架 + 数据层 + 全球态势页 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 跑通“只读同步 → 本地缓存与字典归并 → 模拟声量 → 统一接口 → A 风格前端全局筛选 + 全球态势页（不含大屏）”，打开首页即可按病原/国家/省份查看态势与真实舆情。

**Architecture:** FastAPI 后端定时把 RDS 明细表与预警表只读全量同步到本地 SQLite，同步时完成病原/国家/省份归并；声量由字典驱动的确定性模拟提供者（numpy 立方体）生成；所有接口返回统一信封 `{data, meta}`。Vue 3 前端以 Pinia 保存全局筛选并同步到 URL，态势页由独立卡片组成，每张卡片按 `meta.source` 自动显示「真实/模拟」角标。

**Tech Stack:** Python 3.12 · FastAPI · SQLAlchemy Core 2 · PyMySQL · numpy · APScheduler 3 · PyYAML · pytest ｜ Vue 3 · Vite · TypeScript · Pinia · Vue Router · Element Plus · ECharts 5 · Vitest · Playwright

**Spec:** `docs/superpowers/specs/2026-11-20-yuqing-prototype-design.md`（本计划覆盖 §11 的 M1；视觉参考 `docs/superpowers/specs/assets/style-a-reference.png`）

**M1 不含（留给后续里程碑）：** 字典管理界面（M2）、症状字典与匹配（M3）、会话级演示模式的后端行为（M5；M1 前端只发送 `X-Demo-Mode` 请求头，后端本就读本地缓存）、大屏模式与登录（M5）。

## Global Constraints

- Python 用 `/opt/homebrew/bin/python3.12`，虚拟环境 `backend/.venv`；前端用 pnpm（已装 11.x，Node 25）。
- 访问 RDS 只允许 `SELECT/SHOW/DESCRIBE/DESC`，全部经过 `app.core.readonly.assert_readonly`。
- 凭据只在仓库根目录 `.env`（已在 `.gitignore`）；前端代码与 git 中不得出现任何数据库/Dify 凭据。
- 所有 `/api/*` 响应：`{"data": ..., "meta": {"source": "real"|"mock"|"mixed", "as_of": "YYYY-MM-DD", "note": str|null}}`。（`mixed` 是对 spec §4.6 的补充，仅用于由真实+模拟拼成的组合接口，如 KPI 行。）
- 时间锚点是 `as_of`（数据截至日），不是今天；默认范围 = `[as_of-29, as_of]`。
- 前端**不得硬编码任何病原名、国家名、省份名**；一切选项来自 `/api/meta/*`。
- 地图只能使用 Task 2 生成的地理文件（Natural Earth 中国视角 10m + DataV 中国省级），禁止使用默认事实边界数据。
- UI 文案全部简体中文。
- 视觉 token（spec §12）：`--bg #FFFFFF`、`--ink #0E1726`、`--ink-2 #5B6475`、`--line #E6E8EC`、`--track #F1F3F6`、`--primary #2B3A8C`、`--alert #E5484D`、`--mock-fg #8A5A00 / --mock-bg #FFF4DB`、`--real-fg #1B6B3A / --real-bg #E3F5EA`；数字 `font-variant-numeric: tabular-nums`；指标大数字 30px / 300 字重；卡片 1px 描边、圆角 10px、无投影。
- 图表配色（已用 dataviz 校验器验证，白底）：
  - 病原分类槽位（按字典 `sort` 固定分配，永不按排名重排）：`#2a78d6, #eb6834, #1baf7a, #eda100, #e87ba4, #008300, #6250d6`；第 8 个起一律折叠为「其他」`#9AA1AD`。`color` 为空的病原在多序列图中进入「其他」。
  - 声量顺序色阶（6 档靛蓝）：`#9EA8D2, #8490C4, #6B78B6, #5262A6, #2B3A8C, #18225E`；无数据点 `#E6E8EC`。
  - 状态：常态 `#8A93A3`、关注 `#fab219`、预警/突增 `#E5484D`，必须同时带文字或图标。
  - ≥2 个序列必须有图例；禁止双 Y 轴；数值/标签文字用墨色，不用序列色；折线/面积图带十字准线 tooltip，柱/点带逐项 tooltip；`#1baf7a #eda100 #e87ba4` 对白底对比度 <3:1，环形图等必须有带数值的图例（relief rule）。
- 提交信息结尾加：`Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`

## Review Focus

1. **筛选快速连点导致旧响应覆盖新响应**：用户连续切换病原/国家时，页面必须显示最后一次选择的结果 → Task 10 `useAsync` 测试 `ignores stale responses`。
2. **自定义时间范围部分或全部落在数据覆盖之外**（早于 2025-01-01 或晚于 as_of）：应返回 0/空态，不得 500 或数组越界 → Task 5 `test_range_outside_coverage_returns_zero`，Task 6 `test_filters_end_after_as_of_is_clamped`。
3. **URL 里带着字典中已不存在/已停用的病原编码**（分享的旧链接）：应忽略未知编码并在 `meta.note` 说明，不得 500 → Task 6 `test_unknown_pathogen_codes_ignored_with_note`。
4. **同步中途失败（RDS 超时/断连）**：旧缓存必须完整保留并继续提供服务，同步日志记失败 → Task 4 `test_failed_sync_keeps_previous_cache`。
5. **明细行脏数据**（`pub_time` 非法、`keyword` 为空、`country` 为空/未知）：跳过或打标并计数，不得中断同步 → Task 4 `test_dirty_rows_are_counted_not_fatal`。

---

## File Structure

```
.env.example                         模板（MYSQL_*、LOCAL_DB_PATH、SYNC_*、AS_OF_OVERRIDE、OFFLINE）
scripts/build_geo.py                 下载 NE(中国视角)+DataV → 生成后端种子与前端地理文件
backend/
  requirements.txt  pytest.ini
  seeds/pathogens.yaml               病原种子（手写）
  seeds/countries.json               国家种子（build_geo 生成）
  seeds/provinces.json               省级种子（build_geo 生成）
  app/main.py                        create_app(settings) + lifespan(调度器)
  app/core/config.py                 Settings
  app/core/envelope.py               envelope()
  app/core/readonly.py               assert_readonly() / ReadOnlyViolation
  app/core/filters.py                Filters + parse_filters 依赖
  app/store/schema.py                SQLAlchemy Core 表定义
  app/store/db.py                    make_engine() / init_schema() / meta_get/meta_set
  app/dicts/normalize.py             fold() / Normalizer
  app/dicts/seed.py                  seed_dicts()
  app/dicts/repo.py                  load_normalizer() / list_pathogens() / list_countries() / list_provinces()
  app/sync/source.py                 OpinionSource 协议 + MySQLSource
  app/sync/runner.py                 run_sync() / SyncResult
  app/sync/__main__.py               `python -m app.sync` 手动同步
  app/providers/volume.py            VolumeProvider 协议 + MockVolumeProvider
  app/providers/opinions.py          query_opinions()
  app/providers/warning.py           current_alarms() / alarm_history()
  app/analytics/surge.py             surge_stat()
  app/api/deps.py                    get_settings/get_engine/get_volume/get_as_of
  app/api/meta.py  app/api/opinions.py  app/api/overview.py
  tests/conftest.py  tests/fixtures.py  tests/test_*.py
frontend/
  package.json vite.config.ts tsconfig.json index.html env.d.ts playwright.config.ts
  public/geo/world-dots.json  public/geo/china.json      （build_geo 生成）
  src/main.ts App.vue router.ts
  src/theme/tokens.css  src/theme/element.css  src/theme/chart.ts
  src/api/types.ts  src/api/client.ts  src/api/endpoints.ts
  src/stores/app.ts  src/stores/meta.ts  src/stores/filters.ts
  src/composables/useAsync.ts
  src/utils/colors.ts  src/utils/format.ts
  src/components/layout/AppShell.vue  TopNav.vue  FilterBar.vue
  src/components/common/ChartCard.vue  SourceBadge.vue
  src/components/charts/EChart.vue  Sparkline.vue
  src/components/maps/WorldDotMap.vue  ChinaMap.vue
  src/views/PlaceholderView.vue
  src/views/overview/OverviewView.vue KpiRow.vue CountryRanking.vue PathogenDonut.vue OpinionFeed.vue VolumeTrend.vue SurgeList.vue
  src/**/__tests__/*.spec.ts   e2e/overview.spec.ts
```

---

### Task 1: 后端骨架、配置、响应信封、只读保护

**Files:**
- Create: `.env.example`, `backend/requirements.txt`, `backend/pytest.ini`, `backend/app/__init__.py`, `backend/app/main.py`, `backend/app/core/{__init__,config,envelope,readonly}.py`
- Test: `backend/tests/test_core.py`

**Interfaces:**
- Produces:
  - `Settings`（pydantic-settings，读仓库根 `.env`）：`mysql_host: str = ""`, `mysql_port: int = 6033`, `mysql_user: str = ""`, `mysql_password: str = ""`, `local_db_path: str = "backend/local.db"`（相对仓库根解析为绝对路径）, `sync_enabled: bool = True`, `sync_interval_minutes: int = 60`, `as_of_override: date | None = None`, `offline: bool = False`
  - `envelope(data, *, source: Literal["real","mock","mixed"], as_of: date, note: str | None = None) -> dict`
  - `assert_readonly(sql: str) -> None`，违规抛 `ReadOnlyViolation(ValueError)`
  - `create_app(settings: Settings | None = None) -> FastAPI`；`GET /api/health -> {"status":"ok"}`（不包信封）

- [ ] **Step 1: 建虚拟环境与依赖**

`backend/requirements.txt`：`fastapi uvicorn[standard] sqlalchemy>=2 pymysql cryptography pydantic-settings numpy apscheduler<4 pyyaml httpx pytest`
Run: `cd backend && /opt/homebrew/bin/python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt`
Expected: 安装成功。`pytest.ini`：`[pytest]\ntestpaths = tests\npythonpath = .`

- [ ] **Step 2: 写失败测试 `backend/tests/test_core.py`**

```python
def test_readonly_allows_select_show_describe():
    for sql in ["SELECT 1", "  select * from t", "SHOW TABLES", "DESCRIBE t", "desc t", "/* c */ SELECT 1"]:
        assert_readonly(sql)

def test_readonly_rejects_writes_and_stacked():
    for sql in ["UPDATE t SET a=1", "insert into t values(1)", "DELETE FROM t", "DROP TABLE t",
                "SELECT 1; DROP TABLE t", "REPLACE INTO t VALUES (1)", "SELECT * FROM t INTO OUTFILE '/tmp/x'"]:
        with pytest.raises(ReadOnlyViolation):
            assert_readonly(sql)

def test_envelope_shape():
    e = envelope([1], source="mock", as_of=date(2026, 9, 11))
    assert e == {"data": [1], "meta": {"source": "mock", "as_of": "2026-09-11", "note": None}}

def test_health(client):  # client fixture: TestClient(create_app(Settings(sync_enabled=False, local_db_path=str(tmp_path/"t.db"))))
    assert client.get("/api/health").json() == {"status": "ok"}
```

- [ ] **Step 3: 运行确认失败**

Run: `cd backend && .venv/bin/pytest tests/test_core.py -v` → Expected: FAIL（ImportError）

- [ ] **Step 4: 实现 config / envelope / readonly / main**

`assert_readonly`：去掉 `/*...*/` 与 `-- ` 注释、首尾空白和末尾单个 `;` 后，若仍含 `;` 则违规；首关键字（大写）须在 `{SELECT, SHOW, DESCRIBE, DESC}`；全文（大写）出现 `INTO OUTFILE`/`INTO DUMPFILE` 违规。`.env.example` 列出 Settings 全部字段（`MYSQL_PASSWORD=` 留空）。

- [ ] **Step 5: 运行通过** — `.venv/bin/pytest tests/test_core.py -v` → PASS

- [ ] **Step 6: Commit** — `git add .env.example backend && git commit -m "feat(backend): 骨架、配置、响应信封与只读保护"`

---

### Task 2: 合规地理数据与国家/省份种子

**Files:**
- Create: `scripts/build_geo.py`, `backend/seeds/countries.json`, `backend/seeds/provinces.json`, `frontend/public/geo/world-dots.json`, `frontend/public/geo/china.json`
- Modify: `.gitignore`（加 `scripts/.cache/`）
- Test: `backend/tests/test_geo_seeds.py`

**Interfaces:**
- Produces（文件格式）:
  - `countries.json`: `[{"iso3","name_zh","name_en","continent","lon","lat","pop_est","income_grp","aliases":[...]}]`
  - `provinces.json`: `[{"code":"440000","name_zh":"广东省","short_name":"广东","lon","lat","aliases":[...]}]`
  - `world-dots.json`: `{"bounds":{"lonMin":-180,"lonMax":180,"latMax":78,"latMin":-56},"step":1.5,"isos":[...],"dots":[[lon,lat,isoIdx],...],"centroids":{"USA":[lon,lat],...}}`
  - `china.json`: DataV `100000_full.json` 原样拷贝（供 ECharts `registerMap('china')`）

- [ ] **Step 1: 写失败测试 `backend/tests/test_geo_seeds.py`**（读取生成文件）

```python
def test_countries_china_pov():
    c = {x["iso3"]: x for x in load("backend/seeds/countries.json")}
    assert "TWN" not in c and "HKG" not in c and "MAC" not in c
    assert c["CHN"]["name_zh"] == "中国"
    assert c["CHN"]["continent"] == "亚洲" and c["BRA"]["continent"] == "南美洲"
    assert "中国大陆" in c["CHN"]["aliases"]
    assert "波士尼亚与赫塞哥维纳" in c["BIH"]["aliases"]

def test_provinces_34_with_tw_hk_mo():
    p = {x["code"]: x for x in load("backend/seeds/provinces.json")}
    assert len(p) == 34
    assert p["710000"]["name_zh"] == "台湾省" and p["810000"]["short_name"] == "香港" and p["820000"]["short_name"] == "澳门"
    assert p["540000"]["short_name"] == "西藏"

def test_world_dots_disputed_areas_are_china():
    w = load("frontend/public/geo/world-dots.json")
    def iso_near(lon, lat):
        d = min(w["dots"], key=lambda t: (t[0]-lon)**2 + (t[1]-lat)**2)
        return w["isos"][d[2]]
    assert iso_near(121.5, 24.0) == "CHN"   # 台湾
    assert iso_near(93.6, 27.6) == "CHN"    # 藏南
    assert iso_near(79.5, 35.2) == "CHN"    # 阿克赛钦
    assert iso_near(114.2, 22.4) == "CHN"   # 香港并入
    assert "ATA" not in w["isos"]
```

- [ ] **Step 2: 运行确认失败** — `.venv/bin/pytest tests/test_geo_seeds.py -v` → FAIL（文件不存在）

- [ ] **Step 3: 实现 `scripts/build_geo.py`（用 `python3.12 -I` 运行，只用标准库）**

- 下载到 `scripts/.cache/geo/`（已存在则跳过）：
  - `https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_10m_admin_0_countries_chn.geojson`
  - `https://geo.datav.aliyun.com/areas_v3/bound/100000_full.json`
- 国家：用 `ADM0_A3` 作 iso3；排除 `HKG`/`MAC`（并入中国省级）；`CHN` 的 `name_zh` 覆盖为“中国”；大洲映射 `Asia→亚洲, Europe→欧洲, Africa→非洲, North America→北美洲, South America→南美洲, Oceania→大洋洲, Antarctica→南极洲, 其余→其他`；`lon/lat` 取 `LABEL_X/LABEL_Y`；aliases = `NAME_ZH, NAME, NAME_LONG, ISO_A3, ADM0_A3` 去重 + 手工补充：`CHN: 中国大陆, 中华人民共和国, China, Mainland China`；`BIH: 波士尼亚与赫塞哥维纳`；`USA: 美國, United States`；`GBR: 英國, United Kingdom`。
- 省级：遍历 DataV features，跳过 `adcode` 非 6 位数字的（如九段线 `100000_JD`）；`short_name` = 去掉后缀 `省|市|自治区|壮族自治区|回族自治区|维吾尔自治区|特别行政区`；`lon/lat` 取 `centroid`（缺失用 `center`）；aliases = `name_zh, short_name` + `710000: 台湾, 中国台湾`、`810000: Hong Kong, 中国香港`、`820000: Macau, Macao, 中国澳门`。
- 点阵：经度 −180..180、纬度 78..−56，步长 1.5°；每个格点用包围盒预筛 + 射线法判定所属国家（含洞），**HKG/MAC 命中记为 CHN**，ATA 不输出；`centroids` 取各国 `LABEL_X/LABEL_Y`。
- 输出到四个目标路径（前端目录不存在则创建）。

- [ ] **Step 4: 生成并验证**

Run: `/opt/homebrew/bin/python3.12 -I scripts/build_geo.py && cd backend && .venv/bin/pytest tests/test_geo_seeds.py -v`
Expected: PASS；脚本打印国家数（约 240）、省份数 34、点数（约 6–8k）。

- [ ] **Step 5: Commit** — `git add scripts/build_geo.py .gitignore backend/seeds frontend/public/geo backend/tests/test_geo_seeds.py && git commit -m "feat(geo): 中国视角世界点阵与省级地图、国家/省份种子"`

---

### Task 3: 本地库表结构、字典种子、归并器

**Files:**
- Create: `backend/app/store/{__init__,schema,db}.py`, `backend/app/dicts/{__init__,normalize,seed,repo}.py`, `backend/seeds/pathogens.yaml`
- Test: `backend/tests/test_dicts.py`, `backend/tests/conftest.py`

**Interfaces:**
- Consumes: Task 2 种子文件
- Produces:
  - 表（`schema.py`，SQLAlchemy Core `metadata`）：
    - `pathogen(code PK, name_zh, name_en, category, color NULL, sort INT, enabled BOOL)`；`pathogen_alias(alias_folded PK, alias_raw, pathogen_code)`
    - `country(iso3 PK, name_zh, name_en, continent, lon, lat, pop_est, income_grp)`；`country_alias(alias_folded PK, iso3, province_code NULL)`
    - `province(code PK, name_zh, short_name, lon, lat)`；`province_alias(alias_folded PK, province_code)`
    - `alias_pending(kind, alias_folded, alias_raw, scope, count, first_seen, last_seen, PK(kind, alias_folded))`，`kind ∈ {pathogen,country,province}`
    - `opinion(doc_key PK, scope, doc_id, headline, content, summary, source, pub_type, pub_time TEXT, pub_date TEXT, country_iso3 NULL, province_code NULL, city, url, like_cnt, forward_cnt, reply_cnt, view_cnt)`，索引 `pub_date, country_iso3, province_code`
    - `opinion_pathogen(doc_key, pathogen_code, PK(doc_key,pathogen_code))`，索引 `pathogen_code`
    - `flu_warning(id PK, region_code, region_name, record_type, forecast_type, year, week, start_date, end_date, origin_year, origin_week, forecast_origin_date NULL, horizon, actual_rate NULL, predicted_rate NULL, threshold_rate, level_code, level_name, is_alarm, risk_score NULL, model_version, rule_version, source_metadata TEXT)`
    - `sync_log(id PK auto, started_at, finished_at, status, rows_domestic, rows_overseas, rows_warning, unmatched, skipped, error NULL)`；`meta_kv(key PK, value)`
  - `make_engine(path: str) -> Engine`（SQLite，`check_same_thread=False`）、`init_schema(engine) -> None`、`meta_get(engine, key) -> str | None`、`meta_set(engine, key, value) -> None`
  - `fold(s: str) -> str`：NFKD 去重音符、小写、去首尾空白、内部空白压成单空格
  - `Normalizer(pathogen_alias: dict[str,str], country_alias: dict[str,tuple[str,str|None]], province_alias: dict[str,str])`
    - `.pathogens(raw: str | None) -> tuple[list[str], list[str]]`（按 `;` 拆分 → fold → 精确匹配；返回去重保序的病原编码与未命中原词）
    - `.region(country: str | None, province: str | None) -> tuple[str | None, str | None]`（返回 iso3、省编码；国家别名可直接带出省编码，如“台湾”→`("CHN","710000")`；`country` 为中国且 `province` 可解析时补省编码）
  - `seed_dicts(engine, seeds_dir: Path) -> None`（各字典表为空时才导入，幂等）
  - `load_normalizer(engine) -> Normalizer`；`list_pathogens(engine, enabled_only=True) -> list[dict]`（按 sort）；`list_countries(engine) -> list[dict]`；`list_provinces(engine) -> list[dict]`

`pathogens.yaml` 初始内容（sort 即顺序；前 7 个按 Global Constraints 槽位给 `color`，其余 `color: null`）：

| sort | code | name_zh | name_en | category | aliases |
|---|---|---|---|---|---|
| 1 | influenza | 流感 | Influenza | respiratory | 流感, 甲流, 乙流, 甲型流感, 乙型流感, influenza, gripe, flu, h1n1, h3n2 |
| 2 | covid19 | 新冠 | COVID-19 | respiratory | 新冠, 新冠病毒, 新型冠状病毒, 冠状, covid-19, covid, coronavirus, coronavírus, sars-cov-2, omicron |
| 3 | chikungunya | 基孔肯雅热 | Chikungunya | vector_borne | 基孔肯雅, 基孔肯雅热, chikungunya |
| 4 | dengue | 登革热 | Dengue | vector_borne | 登革热, dengue |
| 5 | rsv | 呼吸道合胞病毒 | RSV | respiratory | 呼吸道合胞病毒, rsv, vsr, vírus sincicial respiratório |
| 6 | avian_flu | 禽流感 | Avian influenza | respiratory | 禽流感, h5n1, h7n9, avian influenza, gripe aviária |
| 7 | hmpv | 人偏肺病毒 | hMPV | respiratory | 人偏肺病毒, hmpv |
| 8 | mycoplasma | 肺炎支原体 | Mycoplasma pneumoniae | respiratory | 肺炎支原体, mycoplasma |
| 9 | rhinovirus | 鼻病毒 | Rhinovirus | respiratory | 鼻病毒, rhinovirus, rinovírus |
| 10 | adenovirus | 腺病毒 | Adenovirus | respiratory | 腺病毒, adenovirus, adenovírus |
| 11 | parainfluenza | 副流感 | Parainfluenza | respiratory | 副流感, parainfluenza |
| 12 | bocavirus | 博卡病毒 | Bocavirus | respiratory | 博卡病毒, bocavirus |
| 13 | enterovirus | 肠道病毒 | Enterovirus | enteric | 肠道病毒, enterovirus |
| 14 | rotavirus | 轮状病毒 | Rotavirus | enteric | 轮状病毒, rotavirus, rotavírus |
| 15 | measles | 麻疹 | Measles | respiratory | 麻疹, measles, sarampo |
| 16 | mumps | 流行性腮腺炎 | Mumps | respiratory | 腮腺炎, mumps, caxumba |
| 17 | rubella | 风疹 | Rubella | respiratory | 风疹, rubella, rubéola |
| 18 | varicella | 水痘 | Varicella | respiratory | 水痘, varicella, varicela |
| 19 | yellow_fever | 黄热病 | Yellow fever | vector_borne | 黄热病, yellow fever, febre amarela |
| 20 | hiv | 艾滋病 | HIV/AIDS | other | 艾滋病, hiv, aids |

- [ ] **Step 1: 写失败测试 `backend/tests/test_dicts.py`**（conftest 提供 `engine` fixture：tmp 路径 + `init_schema` + `seed_dicts(SEEDS_DIR)`）

```python
def test_fold_strips_accents_case_space():
    assert fold("  Rinovírus ") == "rinovirus"
    assert fold("Vírus  Sincicial Respiratório") == "virus sincicial respiratorio"

def test_pathogens_multilabel_and_unmatched(normalizer):
    codes, miss = normalizer.pathogens("influenza;gripe;vsr;covid-19;rinovírus;vírus sincicial respiratório;sars-cov-2")
    assert codes == ["influenza", "rsv", "covid19", "rhinovirus"]
    assert miss == []
    codes, miss = normalizer.pathogens("covid-19;sars")
    assert codes == ["covid19"] and miss == ["sars"]
    assert normalizer.pathogens(None) == ([], [])
    assert normalizer.pathogens("基孔肯雅") == (["chikungunya"], [])

def test_region_resolution(normalizer):
    assert normalizer.region("中国大陆", "广东省") == ("CHN", "440000")
    assert normalizer.region("中国大陆", "西藏自治区") == ("CHN", "540000")
    assert normalizer.region("中国大陆", "台湾省") == ("CHN", "710000")
    assert normalizer.region("台湾", None) == ("CHN", "710000")
    assert normalizer.region("美国", None) == ("USA", None)
    assert normalizer.region("火星", None) == (None, None)

def test_all_overseas_country_names_resolve(normalizer):
    for name in ["美国","巴西","葡萄牙","莫桑比克","越南","安哥拉","英国","塞浦路斯","比利时","芬兰","波士尼亚与赫塞哥维纳","加拿大","日本","西班牙","纳米比亚"]:
        assert normalizer.region(name, None)[0] is not None, name

def test_seed_is_idempotent(engine):
    seed_dicts(engine, SEEDS_DIR)
    assert len(list_pathogens(engine)) == 20
    assert [p["code"] for p in list_pathogens(engine)][:3] == ["influenza", "covid19", "chikungunya"]
    assert list_pathogens(engine)[7]["color"] is None
```

- [ ] **Step 2: 运行确认失败** — `.venv/bin/pytest tests/test_dicts.py -v` → FAIL

- [ ] **Step 3: 实现 schema/db/normalize/seed/repo 与 `pathogens.yaml`**（按上方 Interfaces；种子导入时别名一律存 `fold()` 后的键）

- [ ] **Step 4: 运行通过** — `.venv/bin/pytest tests/test_dicts.py -v` → PASS

- [ ] **Step 5: Commit** — `git commit -am "feat(dicts): 本地库表、字典种子与多语言归并器"`（含新文件先 `git add backend`）

---

### Task 4: 只读同步（RDS → 本地缓存）

**Files:**
- Create: `backend/app/sync/{__init__,source,runner,__main__}.py`
- Modify: `backend/app/main.py`（lifespan 中启动 APScheduler）
- Test: `backend/tests/test_sync.py`, `backend/tests/fixtures.py`

**Interfaces:**
- Consumes: `assert_readonly`、`Normalizer`/`load_normalizer`、表定义、`meta_set`
- Produces:
  - `class OpinionSource(Protocol)`: `fetch_opinions(scope: Literal["domestic","overseas"]) -> Iterator[dict]`；`fetch_flu_warning() -> list[dict]`；`count_daily_count() -> int`
  - `MySQLSource(settings, connect: Callable[..., Any] = pymysql.connect)`（连接工厂可注入，便于测试）：表名常量 `all_world_virus_prediction.public_opinion_domestic|overseas|daily_count`、`global_chinese_public_opinion.public_opinion_flu_warning`；所有 SQL 先过 `assert_readonly`；明细用 `SSCursor` 流式读取；只取 `is_current=1` 的预警行
  - `@dataclass SyncResult(status: Literal["success","failed"], rows_domestic: int, rows_overseas: int, rows_warning: int, unmatched: int, skipped: int, error: str | None)`
  - `run_sync(engine, source: OpinionSource) -> SyncResult`（不抛异常；失败时 status=failed）
  - meta_kv 写入：`as_of`（opinion 最大 `pub_date`）、`last_sync_at`（ISO 时间）、`last_sync_status`、`daily_count_rows`
  - CLI：`cd backend && .venv/bin/python -m app.sync` 打印 SyncResult

规则：
- `doc_key = f"{scope}:{doc_id or _id or id}"`，重复 doc_key 保留第一条。
- `pub_time` 按 `%Y-%m-%d %H:%M:%S`（兼容只有日期）解析；失败 → `skipped += 1` 并跳过该行。
- `content` 截断 2000 字；`summary = summry or content[:120]`。
- 国内行：`region(country, province)`；国外行：`region(country, None)`。未命中的国家/省份名、病原词写入 `alias_pending`（本次同步出现次数为 `count`，更新 `last_seen`，首次出现写 `first_seen`），`unmatched` 为本次未命中原词的去重数。
- 写入方式：先写 `opinion_new / opinion_pathogen_new / flu_warning_new`，全部成功后在一个事务中删除旧表并重命名；任一步异常 → 删除 `*_new`、旧表不动、`sync_log` 记 failed。
- lifespan：`settings.sync_enabled and not settings.offline` 时启动 `BackgroundScheduler`，每 `sync_interval_minutes` 分钟跑一次；若 `opinion` 表为空，启动后立即在后台跑一次。

- [ ] **Step 1: 写测试夹具 `backend/tests/fixtures.py`**

`FakeSource(domestic_rows, overseas_rows, warning_rows, fail_on: str | None = None)`；行字段与真实表一致（`id,_id,doc_id,headline,content,summry,keyword,province,city,country,source,pub_type,pub_time,doc_url,like_cnt,forward_cnt,reply_cnt,view_cnt`）。样例必须包含：`("基孔肯雅","中国大陆","广东省","2025-07-26 09:54:02")`、`("甲流","中国大陆","山东省","2026-02-12 09:51:25")`、`("covid-19","美国",None,"2025-01-01 00:00:00")`、`("gripe;influenza;vsr;covid-19","巴西",None,"2026-09-11 13:05:55")`、一条 `keyword=None`、一条 `pub_time="坏时间"`、一条 `country="火星"`、一条 `keyword="covid-19;sars"`；预警 3 行（1 条 history、2 条 forecast 且 `forecast_origin_date` 相同，其中 1 条 `is_alarm=1`）。

`conftest.py` 增加 fixture `synced_engine`（= `engine` + `run_sync(engine, FakeSource(DOMESTIC, OVERSEAS, WARNING))`），以及小助手 `count(engine, table, **eq)`、`one(engine, table, **eq)`、`pending(engine, kind, alias_raw) -> int | None`、`last_sync_log(engine)`。

- [ ] **Step 2: 写失败测试 `backend/tests/test_sync.py`**

```python
def test_sync_writes_cache_and_meta(engine):
    r = run_sync(engine, FakeSource(DOMESTIC, OVERSEAS, WARNING))
    assert r.status == "success" and r.rows_warning == 3
    assert meta_get(engine, "as_of") == "2026-09-11"
    assert count(engine, "opinion_pathogen", pathogen_code="chikungunya") == 1
    row = one(engine, "opinion", doc_key=f"domestic:{DOMESTIC[0]['doc_id']}")
    assert (row.country_iso3, row.province_code) == ("CHN", "440000")

def test_dirty_rows_are_counted_not_fatal(engine):
    r = run_sync(engine, FakeSource(DOMESTIC, OVERSEAS, WARNING))
    assert r.skipped == 1                                  # 坏时间
    assert pending(engine, "pathogen", "sars") == 1
    assert pending(engine, "country", "火星") == 1
    assert count(engine, "opinion") == len(DOMESTIC) + len(OVERSEAS) - 1   # 只丢坏时间那一行；keyword 为空、国家未知的行仍入库

def test_failed_sync_keeps_previous_cache(engine):
    run_sync(engine, FakeSource(DOMESTIC, OVERSEAS, WARNING))
    before = count(engine, "opinion")
    r = run_sync(engine, FakeSource(DOMESTIC, OVERSEAS, WARNING, fail_on="overseas"))
    assert r.status == "failed" and r.error
    assert count(engine, "opinion") == before
    assert last_sync_log(engine).status == "failed"

def test_mysql_source_only_issues_readonly_sql():
    executed = []
    class Cur:
        def execute(self, sql, *a): assert_readonly(sql); executed.append(sql)
        def fetchall(self): return []
        def fetchone(self): return (0,)
        def fetchall_unbuffered(self): return iter([])
        def __iter__(self): return iter([])
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def close(self): pass
    class Conn:
        def cursor(self, *a, **k): return Cur()
        def close(self): pass
    src = MySQLSource(Settings(sync_enabled=False), connect=lambda **kw: Conn())
    list(src.fetch_opinions("domestic")); list(src.fetch_opinions("overseas")); src.fetch_flu_warning(); src.count_daily_count()
    assert len(executed) >= 4
```

- [ ] **Step 3: 运行确认失败** — `.venv/bin/pytest tests/test_sync.py -v` → FAIL

- [ ] **Step 4: 实现 source / runner / CLI / lifespan 调度**

- [ ] **Step 5: 运行通过** — `.venv/bin/pytest -v` → 全部 PASS

- [ ] **Step 6: Commit** — `git add backend && git commit -m "feat(sync): 只读全量同步、原子替换与待归并队列"`

---

### Task 5: 字典驱动的模拟声量提供者

**Files:**
- Create: `backend/app/providers/{__init__,volume}.py`, `backend/app/core/filters.py`（仅 `Filters` 数据类，解析依赖在 Task 6）
- Test: `backend/tests/test_volume.py`

**Interfaces:**
- Consumes: `list_pathogens/list_countries/list_provinces`、`opinion`/`opinion_pathogen` 表、`meta_get(engine,"as_of")`
- Produces:
  - `@dataclass(frozen=True) Filters(pathogens: tuple[str, ...], country: str | None, province: str | None, start: date, end: date)`（`pathogens` 为空 = 全部启用病原）
  - `class VolumeProvider(Protocol)`: `source: Literal["real","mock"]`；`total(f) -> int`；`by_country(f) -> dict[str,int]`；`by_province(f) -> dict[str,int]`；`by_pathogen(f) -> dict[str,int]`；`daily(f) -> tuple[list[date], dict[str, list[int]]]`（按病原的日序列，范围 `[f.start,f.end]` 每天一项）
  - `MockVolumeProvider(engine, seed: int = 20260911)`，`source = "mock"`；`invalidate()` 清缓存；缓存键 = `meta_get("last_sync_at")` + 字典病原/国家集合
  - 语义：`by_country` 忽略 `f.country/f.province`（地图要显示全部国家）；`by_province` 只看中国；`by_pathogen/daily/total` 受 `f.country`、`f.province` 限制（`country="CHN"` 时为各省之和；有 `province` 时仅该省）

生成规则（立方体 `V[p, region, d]`，`float32`，日期轴 `2025-01-01 … as_of`；region = 非中国国家 + 34 个中国省级；中国国家值 = 各省之和）：
- 国家权重 `w_c = (pop_est/1e6)^0.55 × income`，income：`1. High income: OECD`→1.6，`2. High income: nonOECD`→1.3，`3. Upper middle income`→1.0，`4. Lower middle income`→0.7，`5. Low income`→0.4；按 `w_c` 降序得排名 `rank_c`。
- 省权重 `w_r = 0.5 + 34 × share_r`，`share_r` = 该省真实样本数 / 国内样本总数；中国总权重 = `w_CHN`，按 `w_r` 比例分配到各省。
- 活跃掩码 `A[p,c]`（`h = crc32(f"{p}|{c}") % 100`）：respiratory → `rank_c ≤ 60`；vector_borne → `|lat_c| ≤ 35 且 rank_c ≤ 80 且 h < 60`；enteric/other → `rank_c ≤ 60 且 h < 35`；**只要 (p, region) 存在真实样本则强制活跃**。中国各省对 respiratory 全部活跃。
- 病原基数 `b_p = 0.2 + log1p(n_p)/log1p(max n)`，`n_p` = 该病原真实样本总数；无样本 → 0.2。
- 季节 `s = 1 + a·cos(2π(doy − peak)/365.25)`：respiratory a=0.8，peak 北 15 / 南 196；vector_borne a=0.9，peak 北 228 / 南 46；enteric a=0.5，peak 北 213 / 南 30；other a=0.15，peak 0；`|lat| < 15` 时 a×0.3。
- 周内：周六、周日 ×0.85。噪声：`np.random.default_rng(seed + crc32(f"{p}|{region}")).lognormal(0, 0.15, D)`。
- 真实事件锚定：`r7` = (p, region) 真实样本数的 7 日滚动和；`z = (r7 − median(r7)) / (1.4826·MAD(r7) + 1)`；因子 `F = 1 + min(8, 1.5·max(0, z))`。
- 缩放：令全体日均总量 = `GLOBAL_DAILY_BASE = 42000`。输出时四舍五入为 int。

- [ ] **Step 1: 写失败测试 `backend/tests/test_volume.py`**（下列测试中的 `engine` 一律使用 `synced_engine` fixture）

```python
F30 = Filters((), None, None, date(2026, 8, 13), date(2026, 9, 11))

def test_deterministic(engine):
    assert MockVolumeProvider(engine).by_country(F30) == MockVolumeProvider(engine).by_country(F30)

def test_dictionary_driven_new_pathogen_appears(engine):
    add_pathogen(engine, code="zika", category="vector_borne", name_zh="寨卡")
    assert "zika" in MockVolumeProvider(engine).by_pathogen(F30)

def test_china_equals_sum_of_provinces(engine):
    v = MockVolumeProvider(engine)
    assert v.by_country(F30)["CHN"] == sum(v.by_province(F30).values())

def test_coverage_is_realistic(engine):
    n = len([c for c, x in MockVolumeProvider(engine).by_country(F30).items() if x > 0])
    assert 40 <= n <= 90

def test_daily_series_length_and_filter(engine):
    dates, series = MockVolumeProvider(engine).daily(replace(F30, pathogens=("influenza",), country="USA"))
    assert len(dates) == 30 and list(series) == ["influenza"]

def test_anchor_lifts_real_event(engine):
    v = MockVolumeProvider(engine)
    peak = v.total(Filters(("chikungunya",), "CHN", "440000", date(2025, 7, 20), date(2025, 7, 30)))
    calm = v.total(Filters(("chikungunya",), "CHN", "440000", date(2025, 3, 20), date(2025, 3, 30)))
    assert peak > calm   # 夹具中 2025-07-26 广东有基孔肯雅样本

def test_range_outside_coverage_returns_zero(engine):
    v = MockVolumeProvider(engine)
    assert v.total(Filters((), None, None, date(2024, 1, 1), date(2024, 1, 31))) == 0
    dates, _ = v.daily(Filters((), None, None, date(2026, 9, 1), date(2026, 9, 30)))
    assert len(dates) == 30   # 超出 as_of 的日期补 0，不越界
```

- [ ] **Step 2: 运行确认失败** — `.venv/bin/pytest tests/test_volume.py -v` → FAIL

- [ ] **Step 3: 实现 `MockVolumeProvider`**（numpy 一次性构建立方体并缓存；查询时按日期切片求和，越界部分补 0）

- [ ] **Step 4: 运行通过** — `.venv/bin/pytest tests/test_volume.py -v` → PASS；另跑 `python -c` 计时：在 200+ 国家 × 20 病原 × 620 天上首次构建 < 3s、单次查询 < 50ms。

- [ ] **Step 5: Commit** — `git add backend && git commit -m "feat(volume): 字典驱动、真实事件锚定的模拟声量"`

---

### Task 6: 筛选解析、元数据接口、舆情接口

**Files:**
- Modify: `backend/app/core/filters.py`（加 `parse_filters` 依赖）
- Create: `backend/app/api/{__init__,deps,meta,opinions}.py`, `backend/app/providers/opinions.py`
- Modify: `backend/app/main.py`（挂路由）
- Test: `backend/tests/test_api_meta_opinions.py`

**Interfaces:**
- Consumes: `Filters`、`MockVolumeProvider`、repo 函数、`opinion` 表
- Produces:
  - `get_as_of(engine, settings) -> date`：`as_of_override` > `meta_kv.as_of` > 今天
  - `parse_filters(pathogens: str = "", country: str | None, province: str | None, start: date | None, end: date | None) -> tuple[Filters, str | None]`（第二项为 note）：默认 `end=as_of`、`start=end-29`；`end > as_of` → 截到 as_of（note 说明）；`start > end` → 422；未知/停用病原编码丢弃（note：`已忽略未知病原：x,y`）；未知国家 → 422；`country` 非 CHN 时忽略 `province`
  - `GET /api/meta/as-of` → `data: {"as_of","last_sync_at","last_sync_status","daily_count_rows"}`，source `real`
  - `GET /api/meta/pathogens` → `[{code,name_zh,name_en,category,color,sort,volume}]`（volume = 当前时间范围全球总量），source = 声量提供者 source
  - `GET /api/meta/countries` → `[{iso3,name_zh,name_en,continent,lon,lat,volume}]`
  - `GET /api/meta/provinces` → `[{code,name_zh,short_name,volume}]`
  - `GET /api/opinions?scope=all|domestic|overseas&pathogens&country&province&start&end&q&page=1&size=20`（size ≤ 100）→ `{"items":[{id,scope,headline,summary,source,pub_type,pub_time,country,country_name,province,province_name,pathogens:[code],url}],"total","page","size"}`，按 `pub_time` 倒序，`q` 对 headline/content 做 LIKE；source `real`
  - `query_opinions(engine, f: Filters, scope, q, page, size) -> dict`

- [ ] **Step 1: 写失败测试**

```python
def test_meta_pathogens_ordered_with_volume(client):
    r = client.get("/api/meta/pathogens").json()
    assert r["meta"]["source"] == "mock"
    assert [p["code"] for p in r["data"]][:2] == ["influenza", "covid19"]
    assert all("volume" in p for p in r["data"])

def test_unknown_pathogen_codes_ignored_with_note(client):
    r = client.get("/api/opinions", params={"pathogens": "influenza,not_exist"}).json()
    assert "not_exist" in r["meta"]["note"]

def test_filters_end_after_as_of_is_clamped(client):
    r = client.get("/api/opinions", params={"end": "2026-12-31"}).json()
    assert r["meta"]["as_of"] == "2026-09-11" and r["meta"]["note"]

def test_start_after_end_is_422(client):
    assert client.get("/api/opinions", params={"start": "2026-09-10", "end": "2026-09-01"}).status_code == 422

def test_opinions_filter_country_and_pathogen(client):
    r = client.get("/api/opinions", params={"country": "BRA", "pathogens": "rsv", "start": "2026-09-01"}).json()
    assert r["meta"]["source"] == "real" and r["data"]["total"] == 1
    item = r["data"]["items"][0]
    assert item["country_name"] == "巴西" and set(item["pathogens"]) >= {"influenza", "rsv", "covid19"}

def test_opinions_china_province(client):
    r = client.get("/api/opinions", params={"country": "CHN", "province": "440000", "start": "2025-01-01"}).json()
    assert r["data"]["total"] == 1 and r["data"]["items"][0]["province_name"] == "广东省"
```

- [ ] **Step 2: 运行确认失败** — `.venv/bin/pytest tests/test_api_meta_opinions.py -v` → FAIL
- [ ] **Step 3: 实现 deps / filters 解析 / meta / opinions**（conftest 的 `client` fixture 改为：基于 `synced_engine` 的 db 路径构建 `create_app(Settings(sync_enabled=False, local_db_path=...))`）
- [ ] **Step 4: 运行通过** — `.venv/bin/pytest -v` → 全部 PASS
- [ ] **Step 5: Commit** — `git add backend && git commit -m "feat(api): 全局筛选解析、元数据与舆情接口"`

---

### Task 7: 态势接口与突增检测

**Files:**
- Create: `backend/app/analytics/{__init__,surge}.py`, `backend/app/providers/warning.py`, `backend/app/api/overview.py`
- Test: `backend/tests/test_overview.py`

**Interfaces:**
- Consumes: `parse_filters`、`VolumeProvider`、`flu_warning` 表
- Produces:
  - `surge_stat(values: Sequence[float]) -> dict | None`：取最后 7 天均值 `recent` 与之前 28 天的 `mean/std`；`ratio = recent/mean`，`z = (recent-mean)/(std+1e-9)`；长度 < 35 或 mean=0 → None；返回 `{"recent","baseline","ratio","z","is_surge": ratio >= 1.5 and z >= 2.0}`
  - `current_alarms(engine) -> list[dict]`：最新 `forecast_origin_date` 的 forecast 行中 `is_alarm=1` 的记录；`alarm_history(engine, n=12) -> list[int]`：最近 n 个预测起点各自的预警条数
  - `GET /api/overview/kpis` → `data: [{key,label,value,unit,change,change_kind,spark,source,note}]`，key 依次 `volume`（总声量，unit「条」，change = 相对上一等长周期 %）、`countries`（覆盖国家，change_kind `abs`）、`pathogens`（活跃病原）、`alarms`（预警事件，source `real`，note 形如「南方·ILI」由 region_name 与 source_metadata.source_dataset 拼成）；meta.source `mixed`；spark：范围 ≤ 90 天按日、否则按周，最多 30 点
  - `GET /api/overview/world` → `{"items":[{iso3,name,value,surge}],"max"}`（仅 value>0）
  - `GET /api/overview/china` → `{"items":[{code,name,value,surge}],"max"}`
  - `GET /api/overview/trend` → `{"granularity":"day"|"week","dates":[...],"series":[{pathogen,name,color,values}]}`（范围 > 120 天按周求和，周起点为周一）
  - `GET /api/overview/surges` → 前 20 条 `[{country,country_name,province,province_name,pathogen,pathogen_name,ratio,z,recent,baseline}]` 按 ratio 降序；`country=CHN` 时按省计算，否则按国家计算；surge 计算使用 `[end-34, end]` 的日序列（不受 start 影响）
  - world/china 的 `surge` 字段 = 该地区任一所选病原 `is_surge`

- [ ] **Step 1: 写失败测试**

```python
def test_surge_stat_rules():
    flat = [10.0] * 35
    assert surge_stat(flat)["is_surge"] is False
    spike = [10.0 + (i % 3) for i in range(28)] + [30.0] * 7
    s = surge_stat(spike)
    assert s["is_surge"] is True and s["ratio"] > 2.5
    assert surge_stat([1.0] * 20) is None
    assert surge_stat([0.0] * 35) is None

def test_kpis_shape(client):
    r = client.get("/api/overview/kpis").json()
    assert r["meta"]["source"] == "mixed"
    assert [k["key"] for k in r["data"]] == ["volume", "countries", "pathogens", "alarms"]
    assert r["data"][3]["source"] == "real" and r["data"][3]["value"] == 1
    assert len(r["data"][0]["spark"]) == 30

def test_world_and_china_consistent(client):
    w = client.get("/api/overview/world").json()["data"]
    c = client.get("/api/overview/china").json()["data"]
    chn = next(i for i in w["items"] if i["iso3"] == "CHN")
    assert chn["value"] == sum(i["value"] for i in c["items"])

def test_trend_weekly_for_long_range(client):
    d = client.get("/api/overview/trend", params={"start": "2025-01-01"}).json()["data"]
    assert d["granularity"] == "week" and len(d["dates"]) == len(d["series"][0]["values"])

def test_surges_sorted(client):
    d = client.get("/api/overview/surges").json()["data"]
    assert d == sorted(d, key=lambda x: -x["ratio"])
```

- [ ] **Step 2: 运行确认失败** — `.venv/bin/pytest tests/test_overview.py -v` → FAIL
- [ ] **Step 3: 实现 surge / warning / overview 路由**
- [ ] **Step 4: 运行通过** — `.venv/bin/pytest -v` → 全部 PASS
- [ ] **Step 5: Commit** — `git add backend && git commit -m "feat(api): 态势 KPI、世界/中国分布、趋势与突增检测"`

---

### Task 8: 前端骨架、A 风格主题、导航外壳、接口客户端

**Files:**
- Create: `frontend/package.json`, `vite.config.ts`, `tsconfig.json`, `index.html`, `env.d.ts`, `src/main.ts`, `src/App.vue`, `src/router.ts`, `src/theme/{tokens.css,element.css,chart.ts}`, `src/api/{types,client}.ts`, `src/stores/app.ts`, `src/components/layout/{AppShell,TopNav}.vue`, `src/views/PlaceholderView.vue`
- Test: `frontend/src/api/__tests__/client.spec.ts`

**Interfaces:**
- Produces:
  - `type Source = 'real' | 'mock' | 'mixed'`；`interface Meta { source: Source; as_of: string; note: string | null }`；`interface Envelope<T> { data: T; meta: Meta }`
  - `apiGet<T>(path: string, params?: Record<string, string | number | undefined>): Promise<Envelope<T>>`（去掉 undefined/空串参数；`useAppStore().demoMode` 为真时加请求头 `X-Demo-Mode: 1`；非 2xx 抛 `ApiError(status: number, message: string)`，message 取后端 `detail`）
  - `useAppStore`：`demoMode: boolean`（localStorage 键 `yq.demoMode`），`toggleDemo()`
  - `chart.ts`：`SERIES_COLORS`、`OTHER_COLOR = '#9AA1AD'`、`SEQ_RAMP`、`NO_DATA = '#E6E8EC'`、`STATUS = { normal:'#8A93A3', watch:'#fab219', alert:'#E5484D' }`、`baseChartTheme`（ECharts 主题：文字 `#5B6475`、轴线 `#E6E8EC`、网格线 `#F1F3F6`、字体系统无衬线、tooltip 白底 1px `#E6E8EC` 描边）
  - 路由：`/` → `/overview`；`/overview`（M1 实现）；`/ingest`、`/veracity`、`/warning`、`/agent`、`/reports`、`/resources/knowledge`、`/resources/models`、`/resources/cases` → `PlaceholderView`（显示页面名 + 「将在 M2–M5 交付」）
  - TopNav（参照样稿 A）：左侧品牌「舆情多智能体研判平台 / PUBLIC OPINION INTELLIGENCE」；导航 全球态势｜数据接入｜真伪与线索｜预警预测｜智能体工作台｜报告中心｜支撑资源▾（三子项）；选中项底部 2px 墨黑线；右侧「数据截至 {as_of}」、演示模式开关、（态势页）大屏按钮禁用态并提示「M5 提供」
  - 依赖：`pnpm add vue vue-router pinia element-plus echarts@^5`；`pnpm add -D vite @vitejs/plugin-vue typescript vue-tsc vitest @vue/test-utils jsdom @playwright/test`
  - `vite.config.ts`：`server.proxy['/api'] = 'http://127.0.0.1:8000'`；vitest `environment: 'jsdom'`
  - `package.json` scripts：`dev`、`build`（`vue-tsc --noEmit && vite build`）、`test`（`vitest run`）、`e2e`（`playwright test`）

- [ ] **Step 1: 搭骨架并安装依赖** — `cd frontend && pnpm install` → 成功
- [ ] **Step 2: 写失败测试 `client.spec.ts`**

```ts
it('drops empty params and parses envelope', async () => {
  const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({ data: [1], meta: { source: 'mock', as_of: '2026-09-11', note: null } })))
  vi.stubGlobal('fetch', fetchMock)
  const r = await apiGet<number[]>('/api/x', { a: '', b: undefined, c: 1 })
  expect(fetchMock.mock.calls[0][0]).toBe('/api/x?c=1')
  expect(r.meta.source).toBe('mock')
})
it('sends demo header when demo mode on', async () => { /* setActivePinia; useAppStore().demoMode = true; 断言 headers['X-Demo-Mode'] === '1' */ })
it('throws ApiError with backend detail', async () => { /* 422 {detail:'start 晚于 end'} → ApiError.status 422, message 'start 晚于 end' */ })
```

- [ ] **Step 3: 运行确认失败** — `pnpm test` → FAIL
- [ ] **Step 4: 实现 client / app store / theme / shell / router / placeholder**
- [ ] **Step 5: 运行通过并构建** — `pnpm test && pnpm build` → PASS、构建成功
- [ ] **Step 6: Commit** — `git add frontend && git commit -m "feat(frontend): 骨架、A 风格主题、导航外壳与接口客户端"`

---

### Task 9: 全局筛选（状态 + URL 同步 + 筛选栏）

**Files:**
- Create: `frontend/src/stores/{meta,filters}.ts`, `frontend/src/api/endpoints.ts`（本任务先加 meta 相关）, `frontend/src/components/layout/FilterBar.vue`
- Modify: `AppShell.vue`（数据类页面显示 FilterBar；路由 meta `filters: true` 控制）
- Test: `frontend/src/stores/__tests__/filters.spec.ts`

**Interfaces:**
- Consumes: `apiGet`、`/api/meta/*`
- Produces:
  - `endpoints.ts`：`getAsOf()`、`getPathogens(range)`、`getCountries(range)`、`getProvinces(range)`（返回 `Envelope<...>`，类型在 `types.ts`：`PathogenOpt{code,name_zh,name_en,category,color,sort,volume}`、`CountryOpt{iso3,name_zh,name_en,continent,lon,lat,volume}`、`ProvinceOpt{code,name_zh,short_name,volume}`）
  - `useMetaStore`：`asOf: string | null`、`pathogens`、`countries`、`provinces`、`load()`（as-of 先取，其余并发）、`pathogenByCode(code)`、`countryByIso(iso)`、`provinceByCode(code)`
  - `useFiltersStore`：state `pathogens: string[]`、`country: string | null`、`province: string | null`、`start: string`、`end: string`、`preset: '30d'|'90d'|'1y'|'all'|'custom'`；
    - `toQuery(): Record<string,string>`（只输出非默认值：`pathogens` 逗号拼接、`country`、`province`、`start`/`end` 仅 `custom` 时、`range` 为非 30d 的预设）
    - `applyQuery(q: LocationQueryRaw, asOf: string): void`
    - `params(): Record<string,string>`（给 API：`pathogens,country,province,start,end`）
    - `setCountry(iso: string | null)`（非 CHN 清空 province）、`setPreset(p, asOf)`（`all` 起点 `2025-01-01`）
  - URL 同步：`AppShell` 中 `watch(filters, () => router.replace({ query: filters.toQuery() }), { deep: true })`；首次进入 `applyQuery(route.query, asOf)`；TopNav 链接携带当前 query
  - FilterBar：病原 `el-select multiple filterable collapse-tags`，按 `category`（呼吸道/虫媒/肠道/其他）分组，选项右侧灰字显示 volume（`formatVolume`），占位「全部病原」；国家 `el-select filterable clearable` 按大洲分组，占位「全球」；`country==='CHN'` 时显示省份下拉，占位「全国」；时间：预设分段按钮 近30天/近90天/近1年/全部 + `el-date-picker type="daterange"`（禁用 as_of 之后的日期）

- [ ] **Step 1: 写失败测试 `filters.spec.ts`**

```ts
it('round-trips query', () => {
  const f = useFiltersStore()
  f.applyQuery({ pathogens: 'influenza,rsv', country: 'CHN', province: '440000', range: '90d' }, '2026-09-11')
  expect(f.start).toBe('2026-06-14'); expect(f.end).toBe('2026-09-11')
  expect(f.toQuery()).toEqual({ pathogens: 'influenza,rsv', country: 'CHN', province: '440000', range: '90d' })
})
it('defaults to last 30 days and empty query', () => {
  const f = useFiltersStore(); f.applyQuery({}, '2026-09-11')
  expect([f.start, f.end]).toEqual(['2026-08-13', '2026-09-11']); expect(f.toQuery()).toEqual({})
})
it('clears province when country leaves CHN', () => {
  const f = useFiltersStore(); f.applyQuery({ country: 'CHN', province: '440000' }, '2026-09-11')
  f.setCountry('USA'); expect(f.province).toBeNull()
})
it('custom range is serialized', () => {
  const f = useFiltersStore(); f.applyQuery({ start: '2025-07-01', end: '2025-08-31' }, '2026-09-11')
  expect(f.preset).toBe('custom'); expect(f.toQuery()).toEqual({ start: '2025-07-01', end: '2025-08-31' })
})
```

- [ ] **Step 2: 运行确认失败** — `pnpm test` → FAIL
- [ ] **Step 3: 实现 meta/filters store、endpoints、FilterBar、URL 同步**
- [ ] **Step 4: 运行通过** — `pnpm test` → PASS
- [ ] **Step 5: Commit** — `git add frontend && git commit -m "feat(frontend): 全局筛选状态、URL 同步与筛选栏"`

---

### Task 10: 卡片、图表基础组件、异步加载、配色工具

**Files:**
- Create: `frontend/src/composables/useAsync.ts`, `src/utils/{colors,format}.ts`, `src/components/common/{ChartCard,SourceBadge}.vue`, `src/components/charts/{EChart,Sparkline}.vue`
- Test: `src/composables/__tests__/useAsync.spec.ts`, `src/utils/__tests__/{colors,format}.spec.ts`

**Interfaces:**
- Produces:
  - `useAsync<T>(fetcher: () => Promise<Envelope<T>>, deps: WatchSource | WatchSource[]) → { data: Ref<T|null>, meta: Ref<Meta|null>, loading: Ref<boolean>, error: Ref<string|null>, reload: () => void }`：deps 变化自动重取；每次请求带自增序号，只接受最新序号的结果
  - `pathogenColor(code: string, pathogens: PathogenOpt[]): string | null`（返回字典 `color`；null 表示折叠为「其他」）
  - `foldSeries<T extends { pathogen: string; values: number[] }>(series: T[], pathogens: PathogenOpt[]): { key: string; name: string; color: string; values: number[] }[]`（有色病原按 sort 保序，其余逐点相加为 `{key:'__other', name:'其他', color: OTHER_COLOR}`，放最后；无其他则不输出）
  - `seqColor(t: number): string`（t∈[0,1] 在 `SEQ_RAMP` 上分段线性插值；t<0 或 NaN 返回 `NO_DATA`）
  - `formatVolume(n: number): string`（`<1e4` 原样千分位；`<1e8` → `x.x万`；否则 `x.xx亿`）、`formatPct(x: number): string`（`+12.3%` / `−4.0%`，用 U+2212 负号）
  - `ChartCard` props：`title: string`、`subtitle?: string`、`source?: Source`、`loading?: boolean`、`error?: string|null`、`empty?: boolean`、`emptyText?: string`；emits `retry`；默认插槽放内容；右上 `SourceBadge`
  - `SourceBadge` props `source: Source` → 文案 真实/模拟/混合，配色 real/mock token，mixed 用 `--track` 底 `--ink-2` 字
  - `EChart` props `option: EChartsOption`、`height: string`；内部 `echarts.init(el, baseChartTheme)`、`ResizeObserver` 自适应、卸载时 dispose；emits `click(params)`
  - `Sparkline` props `values: number[]`、`color: string`（SVG，2px 线 + 12% 面积）

- [ ] **Step 1: 写失败测试**

```ts
it('ignores stale responses', async () => {
  const dep = ref(1); const resolvers: Array<(v: any) => void> = []
  const { data } = useAsync(() => new Promise(r => resolvers.push(r)), dep)
  dep.value = 2; await nextTick()
  resolvers[1]({ data: 'new', meta: META }); await flushPromises()
  resolvers[0]({ data: 'old', meta: META }); await flushPromises()
  expect(data.value).toBe('new')
})
it('folds uncolored pathogens into 其他 preserving sort', () => {
  const out = foldSeries([{ pathogen: 'mycoplasma', values: [1, 2] }, { pathogen: 'covid19', values: [3, 4] }, { pathogen: 'hiv', values: [5, 6] }], PATHOGENS)
  expect(out.map(s => s.key)).toEqual(['covid19', '__other'])
  expect(out[1].values).toEqual([6, 8])
})
it('formats volume', () => {
  expect(formatVolume(9876)).toBe('9,876'); expect(formatVolume(1284000)).toBe('128.4万'); expect(formatVolume(321000000)).toBe('3.21亿')
  expect(formatPct(0.123)).toBe('+12.3%'); expect(formatPct(-0.04)).toBe('−4.0%')
})
it('seqColor endpoints', () => { expect(seqColor(0)).toBe('#9ea8d2'); expect(seqColor(1)).toBe('#18225e'); expect(seqColor(NaN)).toBe('#E6E8EC') })
```

- [ ] **Step 2: 运行确认失败** — `pnpm test` → FAIL
- [ ] **Step 3: 实现上述组件与工具**
- [ ] **Step 4: 运行通过** — `pnpm test` → PASS
- [ ] **Step 5: Commit** — `git add frontend && git commit -m "feat(frontend): 卡片、图表基础组件、防竞态加载与配色工具"`

---

### Task 11: 世界点阵地图与中国省级地图

**Files:**
- Create: `frontend/src/components/maps/{WorldDotMap,ChinaMap}.vue`, `frontend/src/components/maps/project.ts`
- Test: `frontend/src/components/maps/__tests__/project.spec.ts`

**Interfaces:**
- Consumes: `/geo/world-dots.json`、`/geo/china.json`、`seqColor`、`STATUS`
- Produces:
  - `project(lon: number, lat: number, w: number, h: number, bounds): [number, number]`（等距圆柱：`x=(lon-lonMin)/(lonMax-lonMin)*w`，`y=(latMax-lat)/(latMax-latMin)*h`）
  - `WorldDotMap` props：`items: {iso3:string,name:string,value:number,surge:boolean}[]`、`max: number`、`selected: string | null`；emits `select(iso3: string)`
    - SVG viewBox `0 0 1000 ${按 bounds 比例}`，点半径 = 步长像素的 0.36 倍；颜色 `seqColor(log1p(v)/log1p(max))`，无数据 `NO_DATA`
    - 选中国家的点用 `--ink`，其余国家点不透明度降至 0.35
    - 突增国家在质心画红圈：`r = 6 + 14·sqrt(v/max)`，`fill-opacity .10`、`stroke #E5484D 1px`，中心实心点 2.5px
    - 声量前 3 国画引线标签「名称 数值」（文字墨色，引线 0.6px）
    - 悬停：最近点所属国家 → tooltip（名称、`formatVolume`、突增时附红色「突增」文字标记）；点击 → `select`
    - 左下图例：「低」+ 6 档色带 +「高」+「○ 声量突增」
  - `ChinaMap` props：`items: {code,name,value,surge}[]`、`max`、`selected: string | null`；emits `select(code)`、`back()`
    - ECharts `registerMap('china', geojson)`；`series.type='map'`、`nameProperty: 'adcode'` 对齐 `code`（adcode 转字符串）；`visualMap` 连续，颜色 `SEQ_RAMP`，取值经 `log1p` 变换；突增省份用 `effectScatter` 红点标在质心；左上「← 返回全球」按钮触发 `back`

- [ ] **Step 1: 写失败测试 `project.spec.ts`**

```ts
const B = { lonMin: -180, lonMax: 180, latMax: 78, latMin: -56 }
it('projects corners and center', () => {
  expect(project(-180, 78, 1000, 372, B)).toEqual([0, 0])
  expect(project(180, -56, 1000, 372, B)).toEqual([1000, 372])
  const [x] = project(0, 0, 1000, 372, B); expect(x).toBe(500)
})
```

- [ ] **Step 2: 运行确认失败** — `pnpm test` → FAIL
- [ ] **Step 3: 实现 `project.ts`、两个地图组件**
- [ ] **Step 4: 运行通过** — `pnpm test` → PASS
- [ ] **Step 5: Commit** — `git add frontend && git commit -m "feat(frontend): 世界点阵地图与中国省级地图"`

---

### Task 12: 全球态势页组装

**Files:**
- Create: `frontend/src/views/overview/{OverviewView,KpiRow,CountryRanking,PathogenDonut,OpinionFeed,VolumeTrend,SurgeList}.vue`
- Modify: `frontend/src/api/endpoints.ts`（加 `getKpis/getWorld/getChina/getTrend/getSurges/getOpinions`）、`types.ts`、`router.ts`
- Test: `frontend/src/views/overview/__tests__/PathogenDonut.spec.ts`

**Interfaces:**
- Consumes: Tasks 8–11 全部；后端 Task 6/7 接口
- Produces（布局与行为）：
  - `OverviewView` 网格：第 1 行 KpiRow（4 等分）；第 2 行 `260px | 1fr | 320px`（CountryRanking｜地图卡｜右栏：PathogenDonut 在上、OpinionFeed 在下）；第 3 行 `2fr | 1fr`（VolumeTrend｜SurgeList）；最小宽度 1280px，间距 12px，页面左右内边距 20px
  - 每块用 `useAsync` 依赖 `filters.params()` 独立加载，包在 `ChartCard` 内，source 来自 `meta.source`；KPI 每张卡用自身 `item.source`
  - KpiRow：标签（12px `--ink-2`）、数值 30px/300、单位小字、变化（`volume` 用 `formatPct`，其余 `+N`；`alarms` 的 note 用 `--alert` 色并带「●」图标）、右下 Sparkline（色：volume `--ink`、countries/pathogens `--primary`、alarms `--alert`）
  - 地图卡：`filters.country === 'CHN'` 显示 ChinaMap（数据 `/overview/china`），否则 WorldDotMap（`/overview/world`）；WorldDotMap `select(iso)` → `filters.setCountry(iso)`；ChinaMap `select(code)` → `filters.province = code`，`back` → `filters.setCountry(null)`
  - CountryRanking：TOP10（中国视图下为省份 TOP10），行 = 序号/名称/细条（`--track` 底、`--primary` 填充，第 1 名 `--alert`）/数值；点击 = 选中
  - PathogenDonut：数据取 `/overview/trend` 各序列求和 → `foldSeries`；环形图（扇区 2px 白间隙）；图例逐项显示「色块 名称 占比% 数值」（relief rule）；单一病原时显示大数字而非环形图
  - OpinionFeed：`/opinions?size=20`，每 60 秒刷新；条目 = 来源（粗）· 地点 · 病原标签（灰底小签）+ 标题两行截断 + 相对时间（以 as_of 为参照）；有 url 时新标签页打开
  - VolumeTrend：堆叠面积图（`foldSeries` 后），图例在上，十字准线 tooltip（逐项数值 + 合计），y 轴 `formatVolume`
  - SurgeList：每行「地区 · 病原 · +xx%（ratio-1）· z=x.x」，左侧红色「▲」图标；点击 → 设置国家（或省）与病原筛选；空态「当前范围内未检测到声量突增」

- [ ] **Step 1: 写失败测试 `PathogenDonut.spec.ts`**

```ts
it('shows legend rows with pct and value for every slice', async () => {
  // 挂载 PathogenDonut，mock getTrend 返回 covid19:[30,30] influenza:[20,20] hiv:[10,10]
  // 断言图例 3 行，按字典 sort 排序：流感 33.3% 40 / 新冠 50.0% 60 / 其他 16.7% 20（「其他」排最后；颜色随病原，不随排名）
})
it('single pathogen renders hero number instead of donut', async () => { /* 只有 influenza → 存在 .hero-number，文本 '40' */ })
```

- [ ] **Step 2: 运行确认失败** — `pnpm test` → FAIL
- [ ] **Step 3: 实现各组件与页面**
- [ ] **Step 4: 运行通过** — `pnpm test && pnpm build` → PASS
- [ ] **Step 5: Commit** — `git add frontend && git commit -m "feat(overview): 全球态势页"`

---

### Task 13: 真实数据联调、端到端冒烟与视觉验收

**Files:**
- Create: `frontend/playwright.config.ts`, `frontend/e2e/overview.spec.ts`, `README.md`（启动说明）
- Modify: `.env`（本地，不提交）

**Interfaces:**
- Consumes: 全部

- [ ] **Step 1: 配置 `.env` 并真实同步**

从 `.env.example` 复制为 `.env`，填入「副本舆情系统入库表说明(1).docx」中的 MYSQL 连接信息。
Run: `cd backend && .venv/bin/python -m app.sync`
Expected: `status='success'`，`rows_domestic≈54480`、`rows_overseas≈54013`、`rows_warning=457`；打印 `unmatched` 数量（预期 > 0，来自国外多语关键词）。

- [ ] **Step 2: 检查待归并队列**

Run: `sqlite3 backend/local.db "select kind, alias_raw, count from alias_pending order by count desc limit 30"`
Expected: 列出未覆盖的高频词。若某病原高频词明显遗漏（出现次数 > 100 且确属已有病原的别名），补进 `seeds/pathogens.yaml` 并删除 local.db 重新同步；记录处理结果到提交信息。

- [ ] **Step 3: 写 e2e `frontend/e2e/overview.spec.ts`**（`playwright.config.ts`：`use.channel = 'chrome'`，`webServer` 同时启动 `uvicorn app.main:app --port 8000`（cwd backend，`SYNC_ENABLED=false`）与 `pnpm dev --port 5173`）

```ts
test('overview renders with real and mock badges, no console errors', async ({ page }) => {
  const errors: string[] = []; page.on('console', m => m.type() === 'error' && errors.push(m.text()))
  await page.goto('/overview')
  await expect(page.getByText('数据截至 2026-09-11')).toBeVisible()
  await expect(page.locator('.kpi-card')).toHaveCount(4)
  await expect(page.getByText('模拟').first()).toBeVisible()
  await expect(page.getByText('真实').first()).toBeVisible()
  await expect(page.locator('.opinion-item').first()).toBeVisible()
  expect(errors).toEqual([])
})
test('selecting China switches to province map and syncs URL', async ({ page }) => {
  await page.goto('/overview'); await page.locator('.country-rank-row', { hasText: '中国' }).click()
  await expect(page).toHaveURL(/country=CHN/); await expect(page.locator('.china-map')).toBeVisible()
})
test('shared URL restores filters', async ({ page }) => {
  await page.goto('/overview?pathogens=chikungunya&country=CHN&start=2025-07-01&end=2025-08-31')
  await expect(page.locator('.filter-bar')).toContainText('基孔肯雅热')
})
```

- [ ] **Step 4: 运行 e2e** — `cd frontend && pnpm e2e` → 3 passed

- [ ] **Step 5: 视觉验收（截图后人工逐项看）**

在 1440×900 与 1920×1080 下截图 `/overview`、`/overview?country=CHN`、`/overview?pathogens=chikungunya&start=2025-07-01&end=2025-08-31`，对照 `docs/superpowers/specs/assets/style-a-reference.png` 与 Global Constraints 检查：文字溢出/重叠、角标是否正确、世界地图台湾/藏南/阿克赛钦着色属中国、中国地图含南海九段线与南海诸岛、图例是否齐全、空态文案、数字是否 tabular。发现问题就地修复并重新截图。

- [ ] **Step 6: README 与提交**

README 写明：后端 venv 安装、`.env` 配置、`python -m app.sync`、`uvicorn app.main:app --reload`、前端 `pnpm dev`、测试命令、`scripts/build_geo.py` 用途与地图合规说明。
Run: `git add README.md frontend/playwright.config.ts frontend/e2e backend/seeds && git commit -m "test(e2e): 态势页冒烟与视觉验收；补充启动说明"`
