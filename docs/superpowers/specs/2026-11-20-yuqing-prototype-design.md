# 舆情多智能体研判与报告生成系统 · 原型设计文档

- 日期：2026-11-20
- 状态：待用户审阅
- 依据材料：`舆情多智能体研判与报告生成_单页(1).pptx`（第 2 页链路图）、`舆情系统入库表说明(1).docx`、对 4 张入库表的只读核查（2026-11-20）
- 视觉参考：`assets/style-a-reference.png`

---

## 0. 目标与成功标准

**做什么**：一个 Vue 3 + FastAPI 的系统原型，把 PPT 第 2 页的“总控智能体 + 五步协同（数据调度 → 线索发现 → 风险研判 → 策略推荐 → 报告生成）+ 三类支撑资源”落成可操作的产品界面，并提供全球舆情态势（可按病原、国家、省份任意指定）。

**给谁用（两种场景同时满足）**
1. **评审/验收演示**：视觉冲击、链路讲得通、现场不翻车（可完全离线运行）。
2. **疾控/业务人员内部试用**：查的是真实数据库数据，能随数据更新。

**成功标准**
- 8 个页面全部可用；凡是有真实数据的模块读真实数据，没有的模块用模拟数据并**自动**标注“模拟”。
- 病原、国家、省份、预警维度**全部由数据/字典驱动**，前端零硬编码；新增病原无需改代码。
- 智能体对话与报告生成对接用户在 Dify 中编写的 Chatflow / Workflow；Dify 未就绪时内置模拟 Dify 可完整演示。
- 浏览器端不出现任何数据库凭据或 Dify 密钥。
- 离线模式下（无外网、无数据库、无 Dify）整套系统可在一台笔记本上一条命令启动并完整演示。

---

## 1. 决策记录

| # | 问题 | 决定 |
|---|---|---|
| D1 | 用途 | 评审演示 + 内部试用（A+B） |
| D2 | 架构 | Vue 3 前端 + Python FastAPI 只读后端；离线模式兜底 |
| D3 | 智能体 | 用户自建 Dify：**Workflow** 负责报告（后端定时调度），**Chatflow** 负责对话；原型只做对接与展示 |
| D4 | 全球声量 | `daily_count` 当前为空 → 先用模拟数据（结构与 `daily_count` 一致），表有数据后切换 |
| D5 | 真伪数据 | 由数据方新建汇总表入库（本文 §4.8 给出建议结构）；建表前用同结构模拟数据 |
| D6 | 屏幕 | 常规业务布局（1440–1920 宽）+ 首页一键大屏模式（1920×1080） |
| D7 | 视觉 | **A · 精密学术期刊风**：纯白、墨黑、单一警示红、细线、大号细体数字；大屏沿用白底 |
| D8 | 页面范围 | 8 个页面全部做（含支撑资源三子页、登录） |
| D9 | 病原/国家 | 不写死；字典存库、界面可维护、自动发现新关键词；下拉框选项来自接口 |
| D10 | 病原选择 | 多选，默认“全部” |
| D11 | 演示模式 | = 离线模式（后端读本地缓存 + 模拟 Dify），按会话切换；**不做**纯静态 JSON 快照（筛选组合无法穷举） |
| D12 | 交付 | 一份设计文档，五个里程碑（M1–M5），每个里程碑可运行可演示 |

---

## 2. 数据现状（2026-11-20 只读核查）

库：阿里云 RDS MySQL（连接信息见“副本”docx，**不入代码库**）。

| 表 | 行数 | 结论 |
|---|---|---|
| `all_world_virus_prediction.public_opinion_daily_count` | **0** | 天级声量表，结构：`id, stat_date, scope, keyword, province_name, country, opinion_count, created_at, updated_at`。当前为空。 |
| `all_world_virus_prediction.public_opinion_domestic` | 54,480 | 判“真”舆情的**每日抽样**（约 100 条/天），2025-01-01 ~ 2026-09-11，557 个日期；`country` 全为“中国大陆”，按 `province` 分布（广东最多，含“台湾省”）；`keyword` 44 种（基孔肯雅、新冠、甲流、乙流、禽流感、RSV、hMPV、登革热、支原体…）；来源以新浪微博、今日头条为主。 |
| `all_world_virus_prediction.public_opinion_overseas` | 54,013 | 每日抽样（约 10 条/天），同期；名义 15 国，实际美国 ≈3.4 万、巴西 ≈2.0 万，其余合计数百；`keyword` 为中/英/葡多语、分号分隔的多标签组合，2148 种写法。 |
| `global_chinese_public_opinion.public_opinion_flu_warning` | 457 | 仅 `region_code=South`（南方）、`source_dataset=ILI`；`history` 169 周（horizon=0）+ `forecast` 288 条（horizon 1–4，`clinical` 与 `clinical_opinion` 两种）；等级 常态/关注/预警，`threshold_rate=0.2398`；单一 batch，全部 `is_current=1`。 |

**关键约束**
- 明细表是**截断抽样**，条数≠声量，**禁止**用明细条数画声量热力；明细表只用于：实时舆情、原文证据、病原/症状占比（样本内）。
- 明细两表**无任何索引**，`pub_time` 为 varchar → 不在 RDS 上做实时聚合（见 §4.2）。
- 数据止于 2026-09-11，以“数据截至日”而非今天为时间锚点（见 §4.1）。
- 预测记录 `actual_rate` 为空，需按 (year, week) 关联 history 才能算误差。
- 真伪处理结果在服务器本地 Parquet，不在库内。

---

## 3. 架构

```
浏览器（Vue 3）——只与原型后端通信
   │  请求头 X-Demo-Mode: 1 → 本会话进入离线模式
   ▼
原型后端（FastAPI，单端口同时托管前端构建产物）
   ├─ providers/    数据提供者（每类数据一个，real/mock 可切换，响应带 meta.source）
   │    opinions(真实) · volume(模拟→daily_count) · veracity(模拟→新建表)
   │    warning(真实) · resources(模拟 + 部分真实) · ingest(真实)
   ├─ sync/         每小时全量同步明细两表所需字段 → 本地 SQLite，同步时完成病原/国家/症状归并
   ├─ dicts/        病原 / 国家 / 省份 / 症状 字典（SQLite，可在界面维护，含待归并队列）
   ├─ dify/         Chatflow SSE 转发、Workflow 异步执行、事件归一化、阶段映射、模拟 Dify
   ├─ scheduler/    APScheduler（SQLite jobstore）定时生成报告
   ├─ auth/         登录（JWT httpOnly Cookie）、角色（管理员 / 普通用户）
   └─ local.db      SQLite：缓存、字典、报告、任务、用户、同步日志
        │                         │
        ▼                         ▼
 阿里云 MySQL（只读）            Dify（Chatflow / Workflow / Knowledge API）
```

**技术选型**

| 层 | 选型 |
|---|---|
| 前端 | Vue 3 + Vite + TypeScript + Pinia + Vue Router |
| UI 组件 | Element Plus（按 A 风格重写主题变量） |
| 图表 | ECharts 5（时间序列、环形图、中国省级地图、热力图） |
| 世界地图 | 自绘 SVG 点阵（构建期由 GeoJSON 预计算点位），与 A 风格样稿一致 |
| Markdown | markdown-it + 自定义 `chart` 代码块渲染 |
| 后端 | FastAPI + SQLAlchemy Core（PyMySQL，只读）+ httpx（SSE）+ APScheduler + SQLite |
| Word 导出 | 后端 Markdown → DOCX（python-docx） |
| PDF 导出 | 浏览器打印 + 专用打印样式 |

**演示模式的两种形态**

| 形态 | 触发 | 行为 |
|---|---|---|
| 会话级演示模式 | 已登录用户点右上角开关（请求头 `X-Demo-Mode: 1`） | 本会话的数据读本地缓存快照、Dify 走模拟；其他用户不受影响；登录状态不变 |
| 整机离线启动 | 启动参数 `--offline` | 不连数据库、不连 Dify；使用随程序携带的预同步 `local.db`；内置演示账号自动登录 |

预同步：提供 `scripts/export_offline_db` 在联网环境下完成一次同步并导出 `local.db`，拷贝到演示笔记本即可。

**三条贯穿原则**
1. **模拟角标数据驱动**：所有接口返回 `meta.source`，前端据此显示「真实/模拟」，页面不写死。
2. **不悄悄降级**：真实模式下外部依赖失败要明说，不自动换成模拟。
3. **凭据只在后端**：数据库、Dify 密钥只存在于后端 `.env`。

---

## 4. 数据层

### 4.1 数据截至日（as_of）
- 默认取本地缓存中明细两表 `MAX(pub_time)` 的日期（当前 2026-09-11），可在配置中覆盖。
- 所有“近 N 天”范围以 as_of 为终点；页面顶部常显“数据截至 YYYY-MM-DD”。

### 4.2 本地同步缓存
- 每小时（可配）对 `public_opinion_domestic`、`public_opinion_overseas` **全量拉取**所需字段：`id, doc_id, headline, content(截断 2000 字), summry, keyword, province, city, country, source, pub_type, pub_time, 互动计数`。
- 同步时完成：时间解析、病原多标签归并、国家/省份编码、症状匹配；写入 SQLite 后原子替换。
- `flu_warning` 全表同步（457 行），只保留 `is_current=1`。
- `daily_count` 每次同步时检查行数，>0 时在数据接入页提示“声量表已有数据，可切换为真实来源”（切换由配置项完成，不自动切换）。
- 同步失败：保留旧缓存，记录同步日志，前端横幅提示。

### 4.3 病原字典（不写死）
- 表：`pathogen(code, name_zh, name_en, category, color, sort, enabled)`、`pathogen_alias(alias, lang, pathogen_code)`。
- 首次启动从种子文件导入初始别名（覆盖当前已知 44 个国内关键词与国外高频词），之后**全部在界面维护**。
- 归并规则：关键词按 `;` 拆分 → 小写、去空白 → 查别名表 → 一条舆情可得多个病原标签。
- 未命中的关键词进入 `alias_pending(alias, scope, count, first_seen, last_seen)` 待归并队列，在界面上可指派到已有病原或新建病原；指派后下次同步生效（也可手动触发重新归并）。
- `category`（呼吸道/虫媒/肠道/其他）用于模拟数据的季节模板和下拉分组。
- 病原颜色：新建时从分类色板自动分配，可手动改。

### 4.4 国家与省份字典
- 内置约 200 个国家/地区（中文名、英文名、ISO3、大洲、地图质心），外加别名表（如“美国”“波士尼亚与赫塞哥维纳”→ISO3）。未命中进入待归并队列。
- 省级：中国 34 个省级行政区（含台湾省、香港、澳门），别名表处理“广东”“广东省”等写法。
- **地图合规**：世界地图与中国地图须使用符合中国审图要求的底图（台湾、藏南、阿克赛钦等归属与国家标准地图一致；中国地图含南海诸岛）。实现时优先选用 Natural Earth 的中国视角（CHN POV）数据或国家标准地图服务提供的数据；具体数据源在 M1 中核实，核实前不得使用默认事实边界版本对外演示。

### 4.5 症状字典
- 表：`symptom(code, name_zh, aliases)`，初始含发热、咳嗽、咽痛、皮疹、关节痛、肌肉痛、腹泻、呕吐、呼吸困难等，可在界面维护。
- 同步时对 `headline + content` 做关键词匹配，生成样本内“症状×省份×日期”提及计数。

### 4.6 接口约定
统一响应：
```json
{ "data": ..., "meta": { "source": "real|mock", "as_of": "2026-09-11", "note": "可选说明" } }
```
统一筛选参数：`pathogens`（逗号分隔，空=全部）、`country`（ISO3）、`province`（省编码）、`start`、`end`。

| 分组 | 接口 | 来源 |
|---|---|---|
| 元数据 | `GET /api/meta/as-of` · `/meta/pathogens` · `/meta/countries` · `/meta/provinces` · `/meta/warning-dims` | 字典 + 数据计数 |
| 态势 | `GET /api/overview/kpis` · `/overview/world` · `/overview/china` · `/overview/trend` · `/overview/surges` | 声量=模拟 |
| 舆情 | `GET /api/opinions`（scope、筛选、关键词、分页） | 真实 |
| 接入 | `GET /api/ingest/status` · `/ingest/daily` · `/ingest/sources` · `/ingest/sync-logs`；`POST /api/ingest/sync`（管理员） | 真实 |
| 字典 | `GET/POST/PUT/DELETE /api/dicts/{pathogens,countries,provinces,symptoms}`；`GET /api/dicts/pending`；`POST /api/dicts/pending/{id}/assign` | 本地 |
| 真伪 | `GET /api/veracity/summary` · `/trend` · `/sources` · `/samples` | 模拟→新表 |
| 线索 | `GET /api/clues/surges` · `/clues/symptoms` · `/clues/leads` | 突增=模拟声量；症状=真实 |
| 预警 | `GET /api/warning/series` · `/warning/latest` · `/warning/backtest` · `/warning/timeline` | 真实 |
| 资源 | `GET /api/resources/knowledge` · `/resources/models` · `/resources/cases` · `/resources/cases/match` | 模拟（知识库可接 Dify；ILI 模型真实） |
| 智能体 | `POST /api/agent/chat`（SSE）· `POST /api/agent/stop` · `POST /api/agent/feedback` · `GET /api/agent/conversations` | Dify |
| 报告 | `GET/POST /api/reports` · `GET /api/reports/{id}` · `GET /api/reports/{id}/progress` · `POST /api/reports/{id}/retry` · `PUT /api/reports/{id}/review` · `GET /api/reports/{id}/export.docx` | Dify |
| 定时 | `GET/POST/PUT/DELETE /api/schedules` | 本地 |
| 认证 | `POST /api/auth/login` · `/auth/logout` · `GET /api/auth/me` | 本地 |

### 4.7 模拟声量生成
- 结构与 `daily_count` 一致：`stat_date, scope, keyword(=病原编码), province_name, country, opinion_count`。
- 读取字典中**全部启用的病原与国家**生成；字典新增即生效。
- 固定随机种子，结果可复现。
- 季节模板按病原分类：呼吸道类北半球冬季高峰、南半球相反；虫媒类夏秋高峰；叠加周内波动与噪声。
- **锚定真实事件**：用本地缓存中真实样本的病原日占比识别显著峰值（如 2025 年 7–8 月广东佛山基孔肯雅热、2025 年 5–6 月新冠 NB.1.8.1 波次），在对应地区/时段注入峰值，使模拟声量与真实原文叙事一致。
- 中国按省级生成；台湾省作为中国省级单位处理。

### 4.8 建议新建的真伪表（交数据方确认）
**① `public_opinion_veracity_daily`（每日统计）**

| 字段 | 类型 | 说明 |
|---|---|---|
| id | bigint PK | |
| stat_date | date | |
| scope | varchar(16) | domestic / overseas |
| source | varchar(64) | 平台 |
| pathogen | varchar(64) | 病原（与字典编码或关键词一致） |
| country | varchar(64) | |
| province_name | varchar(64) | 国外为空 |
| total_cnt / true_cnt / false_cnt / uncertain_cnt | bigint | |
| model_version | varchar(64) | |
| created_at | datetime | |

唯一键：`(stat_date, scope, source, pathogen, country, province_name, model_version)`。

**② `public_opinion_veracity_sample`（判定样本，每天每类抽若干条）**

| 字段 | 类型 | 说明 |
|---|---|---|
| id | bigint PK | |
| doc_id | varchar(255) | 可关联明细表 |
| stat_date, scope, source, pathogen, country, province_name | 同上 | |
| headline / content | text | content 可截断 |
| label | varchar(16) | true / false / uncertain |
| confidence | double | 0–1 |
| reasons | json | 判定依据要点数组 |
| model_version | varchar(64) | |
| created_at | datetime | |

建表前原型按此结构生成模拟数据；字段可按真伪模型实际输出调整。

### 4.9 预警表用法
- 维度（地区、指标 `source_metadata.source_dataset`、预测类型）全部从表中读取，作为下拉选项。
- 实际值：`record_type=history`；预测：`record_type=forecast`，取最新 `forecast_origin_date` 的 horizon 1–4 作为“当前预测”。
- 回测误差：forecast 按 (year, week) 关联 history 的 `actual_rate`，按 `forecast_type × horizon` 计算 MAE、MAPE，用于“加入舆情后的增益”对比。
- `source_metadata` 中的 `opinion_complete_week`、`clinical_end_week` 等用于展示数据完整度。

---

## 5. 页面设计

### 5.0 通用框架
- **顶部导航**：全球态势｜数据接入｜真伪与线索｜预警预测｜智能体工作台｜报告中心｜支撑资源 ▾（知识库 / 模型池 / 案例库）
- **右上**：数据截至日、演示模式开关、大屏按钮（仅态势页）、用户菜单
- **全局筛选栏**（数据类页面显示）：病原（可搜索、多选、按分类分组、默认全部）· 国家（可搜索、按大洲分组）· 省份（选中中国后出现）· 时间范围。筛选状态存于 Pinia 并同步到 URL query，跨页面共享，链接可分享复现。
- **卡片**：每张图表卡片独立加载/空态/错误态，右上角按 `meta.source` 自动显示「真实」/「模拟」角标。

### 5.1 全球态势（首页）
- 4 张指标卡：总声量、覆盖国家数、活跃病原数、预警事件数（带走势小图）。
- 主区三栏：
  - 左：国家声量排行 TOP10（点击 = 选中该国家）
  - 中：世界点阵地图（颜色 = 声量对数刻度；红圈 = 声量突增国家）；选中中国时切为省级地图（ECharts），带返回
  - 右：病原构成环形图 + 实时舆情滚动（真实原文）
- 底部：声量趋势（按病原堆叠面积）+ 突增事件列表
- **大屏模式**：固定 1920×1080、无滚动条；病原自动轮播、舆情自动滚动、时钟；保持 A 风格白底。

### 5.2 数据接入
- 顶部全链路流程图：数据源 → 真伪模型 → 入库 → 声量统计 → 预警模型；节点状态 正常 / 延迟 / **待接入**（如实显示 `daily_count` 为空、真伪表未建）。
- 表卡片：4 张现有表 + 真伪表（待建），显示行数、最新数据时间、新鲜度。
- 近 90 天每日入库量（国内/国外）、来源平台占比、地区覆盖。
- 同步日志；管理员可手动触发同步。
- **字典管理**页签（管理员）：病原、国家、省份、症状四套字典的增删改；待归并队列（按出现次数排序，可指派/新建）。

### 5.3 真伪与线索（PPT 第 02 步）
- **真伪研判**页签：真/假/存疑数量与占比及趋势；各平台假信息率排行；样本明细表（展开看置信度与判定依据）。
- **线索发现**页签：
  - 声量突增：近 7 日均值相对前 28 日基线，增幅与 z 值同时超阈值（阈值可配）→ 事件卡片
  - 症状聚集（真实）：症状 × 省份热力图，标注“样本内提及率”
  - 潜在早期线索：突增 + 症状聚集合并成线索卡片，附真实原文证据

### 5.4 预警预测
- 下拉：地区、指标、预测类型（来自 `/meta/warning-dims`）。
- 主图：历史实际值 + 最新一期 1–4 周预测；阈值线；背景按 常态/关注/预警 着色。
- 模型对比：`clinical` vs `clinical_opinion` 各 horizon 回测误差柱状图（“加入舆情后准了多少”）。
- 当前预警卡：本周等级、风险分、未来 4 周预测、`model_version` / `rule_version`、舆情完整周。
- 风险等级时间轴：按周色带。

### 5.5 智能体工作台（Dify Chatflow）
- 三栏：会话列表｜对话区（流式输出）｜执行过程与证据。
- 五阶段进度：按 §6.4 阶段映射点亮“数据调度 / 线索发现 / 风险研判 / 策略推荐 / 报告生成”；未映射节点按原始名称展示。
- 证据：Dify `retriever_resources` 显示为参考资料卡片。
- `chart` 代码块渲染为图表（§6.5）。
- 当前全局筛选作为 inputs 传入；快捷提问模板随当前病原自动填充。
- 点赞/点踩 + 评语 → Dify feedback 接口（“专家复核与反馈”）。
- “转为报告”：存入报告中心（来源=对话转存）。

### 5.6 报告中心（Dify Workflow）
- 列表：按类型（态势分析 / 策略应对）、周期、病原、状态（生成中 / 成功 / 失败）、来源（定时 / 手动 / 对话转存）筛选。
- 阅读页：期刊式排版、左侧目录、`chart` 块渲染、元信息（生成时间、数据截至日、输入参数、Dify 运行 ID、耗时、tokens）、专家复核状态（待复核 / 已复核）与复核意见。
- 立即生成：参数弹窗 → 异步任务 → 五阶段进度。
- 定时任务（管理员）：每日/每周预设时间、参数、启停、上次结果、下次运行时间。
- 导出：Word（后端）、PDF（打印样式）。

### 5.7 支撑资源
- **领域知识库**：文档列表、分类、搜索、预览；配置 `DIFY_DATASET_KEY` 时读 Dify 知识库真实数据，否则模拟。
- **预测模型池**：模型卡片（病种、地区、指标、版本、回测误差、状态）；南方 ILI 为真实（版本来自预警表、误差为后端计算），其余模拟。
- **历史案例与策略库**：案例卡片（事件、时间、地区、病原、措施、效果）、策略条目（适用条件）；“按当前态势匹配相似案例”演示（模拟）。

### 5.8 登录
- 账号密码，用户存本地库；初始管理员由命令行脚本创建。
- 角色：管理员（字典管理、定时任务、手动同步）/ 普通用户（查看、对话、生成报告、复核）。
- A 风格登录页：左品牌区 + 点阵地图，右表单。
- 整机离线启动（`--offline`）时免登录，以内置演示账号进入；会话级演示模式开关不改变登录状态（见 §3）。

---

## 6. Dify 对接

### 6.1 Workflow（报告）契约
| 方向 | 字段 | 说明 |
|---|---|---|
| 输入 | `report_type` | `situation` 态势分析 / `strategy` 策略应对 |
| | `period_start`, `period_end`, `as_of` | YYYY-MM-DD |
| | `pathogens`, `countries`, `provinces` | 逗号分隔字符串，空=全部 |
| 输出 | `report_markdown` | **必需**，可含 `chart` 代码块 |
| | `title`, `summary`, `risk_level` | 可选，用于列表与筛选 |

每种 `report_type` 可配置独立 API Key（一个工作流分支或两个工作流均可）。

### 6.2 Chatflow（对话）契约
inputs 同上（无 `report_type`）；`query` = 用户问题；`user` = 系统用户名；`conversation_id` 由 Dify 返回并在本地会话列表中保存。

### 6.3 报告生成流程
1. 新建报告记录（状态=生成中）。
2. 以 **streaming** 模式调用 `/v1/workflows/run`，记录 `node_started / node_finished` 进度；前端轮询 `/api/reports/{id}/progress`。
3. `workflow_finished` 后保存 `outputs`、`workflow_run_id`、耗时、tokens，状态=成功/失败（含错误信息）。
4. 限制：单次超时 15 分钟；全局并发 ≤ 2；失败不自动重试，提供“重试”。

### 6.4 定时调度与阶段映射
- APScheduler + SQLite jobstore；`coalesce=True`、`misfire_grace_time=3600`（停机错过的任务重启后 1 小时内补跑一次）。
- 周期推算锚点：`min(今天, as_of)`；预设“上一完整周”“昨日”“近 7 天”等；实际周期写入报告元信息。
- 阶段映射（后端配置文件）：按 Dify 节点标题关键词匹配五阶段，默认 `数据调度|调度` → 01，`线索` → 02，`研判|风险` → 03，`策略` → 04，`报告` → 05。

### 6.5 `chart` 代码块约定
````
```chart
{ "type": "line|bar|pie", "title": "标题",
  "x": ["2026-W30", "2026-W31"],
  "series": [ { "name": "流感", "data": [12, 18] } ],
  "unit": "条" }
```
````
前端解析失败时退化为显示原始代码块，不影响正文。该约定为可选：Dify 不输出 `chart` 块时报告照常显示。

### 6.6 对话转发
- `POST /api/agent/chat` → 后端以 streaming 调 `/v1/chat-messages`，把 Dify 事件归一化为：`delta`（文字片段）、`stage`（阶段进度）、`citations`、`end`（含 message_id）、`error`。
- 停止：调 Dify 停止接口；反馈：`/v1/messages/{id}/feedbacks`。

### 6.7 模拟 Dify（`DIFY_MODE=mock` 或离线模式）
- 按 Dify 真实 SSE 事件格式输出五阶段节点事件与逐字回答。
- 回答与报告中的数字、等级、代表性原文**取自本地缓存真实数据**，并带 `chart` 块。

### 6.8 配置（`.env`）
`DIFY_BASE_URL`、`DIFY_CHAT_KEY`、`DIFY_WORKFLOW_KEY_SITUATION`、`DIFY_WORKFLOW_KEY_STRATEGY`、`DIFY_DATASET_KEY`（可选）、`DIFY_MODE=real|mock`。

> 以上按 Dify 标准接口设计；用户 Dify 版本未知，接口可用后用真实返回核对 SSE 字段（对应 Dify 应用“访问 API”页文档）。

---

## 7. 异常处理

| 情况 | 处理 |
|---|---|
| 数据库不可达 | 沿用上次缓存；顶部横幅“数据同步失败，当前显示 xx 时的数据” |
| Dify 不可达（真实模式） | 明确报错并可重试；**不自动切模拟**；提示可切演示模式 |
| 筛选结果为空 | 空态说明（如“所选国家暂无该病原数据”） |
| 单卡片接口失败 | 卡片内错误态 + 重试，不影响其他卡片 |
| 关键词无法归并 | 进入待归并队列，不丢数据 |
| `chart` 块解析失败 | 显示原始代码块 |
| 报告生成超时/失败 | 状态=失败 + 错误原因 + 重试按钮 |

---

## 8. 安全

- 数据库与 Dify 凭据仅在后端 `.env`；`.env`、`.superpowers/`、含密码的“副本”docx 写入 `.gitignore`。
- 数据库访问层只允许 `SELECT/SHOW/DESCRIBE`，由测试证明写语句被拒绝。
- **建议数据方另开只读账号**替换当前 DBA 账号。
- RDS 白名单需加入部署服务器 IP；原则上不开放 `0.0.0.0/0`。
- 登录凭证：JWT httpOnly + SameSite Cookie；密码 bcrypt 哈希。

---

## 9. 测试

- **后端（pytest，使用测试 SQLite 夹具，不连真实库）**：病原归并（多标签、多语、待归并）、国家/省份归并、症状匹配、模拟数据可复现、突增检测、预警关联与回测误差、Dify SSE 归一化（录制事件夹具）、定时周期推算、权限、只读保护、接口契约（`meta.source` 必有）。
- **前端（Vitest）**：筛选状态 ↔ URL 同步、`chart` 块解析、SSE 客户端、角标逻辑。
- **端到端（Playwright，离线模式）**：8 个页面冒烟；1440 宽与 1920×1080 大屏截图检查。
- 图表实现遵循 `dataviz` 规范（配色、轴、图例、无障碍）。

---

## 10. 部署与目录

```
课题一系统原型/
├── docs/superpowers/specs/      设计文档与视觉参考
├── backend/
│   ├── app/{api,providers,sync,dicts,dify,scheduler,auth,core}/
│   ├── seeds/                   字典种子、模拟案例/知识库种子
│   └── tests/
├── frontend/
│   └── src/{views,components,stores,api,theme,utils}/
├── scripts/                     同步、建管理员、截图等
└── .env.example
```

- 开发：Vite dev server + uvicorn。
- 内网试用：前端构建产物由 FastAPI 托管，单端口；可选 Nginx 反代。
- 评审演示：同一程序在笔记本运行，离线模式；提供一条命令启动脚本。

---

## 11. 里程碑

| 里程碑 | 内容 | 可演示结果 |
|---|---|---|
| M1 | 项目骨架、A 风格主题、后端数据层（同步、字典、模拟声量、接口约定）、全局筛选、**全球态势页**（不含大屏） | 打开首页即可按病原/国家/省份查看态势与真实舆情 |
| M2 | 数据接入页（含字典管理）、预警预测页 | 链路状态、入库情况、ILI 预测与模型对比 |
| M3 | 真伪与线索页 | 真伪研判（模拟）、症状聚集（真实）、早期线索 |
| M4 | Dify 对接：智能体工作台、报告中心、定时任务、模拟 Dify | 对话与报告全流程（真实或模拟 Dify） |
| M5 | 支撑资源三子页、登录与权限、大屏模式、离线演示打包 | 完整系统，一条命令离线演示 |

每个里程碑单独出实施计划。

---

## 12. 视觉规范（A · 精密学术期刊风）

参考图：`assets/style-a-reference.png`

| Token | 值 | 用途 |
|---|---|---|
| `--bg` | `#FFFFFF` | 页面与卡片底色 |
| `--ink` | `#0E1726` | 主文字、主按钮、选中态 |
| `--ink-2` | `#5B6475` | 次级文字 |
| `--line` | `#E6E8EC` | 卡片描边、分隔线（1px） |
| `--track` | `#F1F3F6` | 进度条底、标签底 |
| `--primary` | `#2B3A8C` | 数据主色（声量渐变终点） |
| `--ramp-start` | `#B9C0D6` | 声量渐变起点 |
| `--alert` | `#E5484D` | 唯一警示色（突增、预警） |
| `--mock-fg/bg` | `#8A5A00` / `#FFF4DB` | 「模拟」角标 |
| `--real-fg/bg` | `#1B6B3A` / `#E3F5EA` | 「真实」角标 |

- 字体：PingFang SC / 系统无衬线；数字 `tabular-nums`；指标大数字 30px 细体（300）。
- 卡片：1px 描边、无投影或极轻投影、圆角 8–10px。
- 导航选中：底部 2px 墨黑下划线；筛选选中：墨黑实底胶囊。
- 预警等级色：常态 = 中性灰、关注 = 琥珀、预警 = `--alert`。
- 病原分类色板由字典分配，遵循 `dataviz` 分类色规范，保证多病原同屏可区分。

---

## 13. 外部依赖与待确认事项

| 事项 | 负责方 | 影响 |
|---|---|---|
| 只读数据库账号 | 数据方 | 替换 DBA 账号（安全） |
| `daily_count` 填充计划（覆盖国家/病原范围） | 数据方 | 全球声量由模拟切真实 |
| 真伪两张表建表与入库 | 数据方 | 真伪页由模拟切真实 |
| Dify Chatflow / Workflow 按 §6 契约实现，提供 Base URL 与 Keys、Dify 版本 | 用户 | 智能体与报告由模拟切真实 |
| Dify 节点命名对齐五阶段（或提供映射） | 用户 | 五阶段进度展示 |
| 部署服务器 IP 加入 RDS 白名单 | 运维 | 内网试用可连库 |
| 合规地图数据源核实（§4.4） | 开发（M1） | 对外演示合规 |

---

## 14. 不在本期范围

- 真伪模型、预测模型本身的训练与推理（原型只读取其结果）。
- 自建大模型调用与提示词工程（全部在 Dify 中完成）。
- 多租户、细粒度权限、审计日志。
- 报告版本比对、协同编辑。
- 移动端适配。
