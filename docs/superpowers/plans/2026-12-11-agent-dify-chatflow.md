# 智能体工作台接入 Dify Chatflow Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 智能体工作台改为与真实 Dify Chatflow 对话：左栏是 Dify 对话历史，中栏是真实回答（正文、表格、趋势图、Word），右栏按 Dify 实际节点显示执行过程；所有智能体接口由统一访问码保护。

**Architecture:** FastAPI 新增 `app/dify/` 模块：`DifyClient`（异步 httpx）调用 Dify，`RunState` 把 Dify 原始事件整理成前端事件并清洗节点输出，`runner` 在后台任务里跑完整次运行，同时把执行过程写入单独的 `agent.db`。前端通过 `/api/agent/*` 读取数据，`fetch` 加流式读取消费 SSE，用纯函数 reducer 把事件合并进对话轮次，再交给几个小组件渲染。

**Tech Stack:** Python 3.12 · FastAPI · httpx (AsyncClient / MockTransport) · SQLAlchemy Core · pytest ｜ Vue 3 · TypeScript · markdown-it · Vitest · Playwright（仅用于手动验收截图）

**Spec:** `docs/superpowers/specs/2026-12-11-agent-dify-chatflow-design.md`（下文以「设计 §x」引用）

## Global Constraints

- 在分支 `feat/agent-dify` 上开发（当前在 `main`，Task 1 第一步建分支）。提交信息沿用仓库风格：`type(scope): 中文描述`。
- **Dify 地址、Dify 密钥、内部服务的 `X-API-Key` 只能出现在仓库根目录的 `.env` 里**，代码、测试、夹具、文档、README 一律不得出现。每次提交前运行下面的检查，必须没有输出：
  `git diff --cached -U0 | grep -nE 'app-[A-Za-z0-9]{16,}|[Xx]-[Aa][Pp][Ii]-[Kk]ey: *[0-9a-f]{16,}|\b([0-9]{1,3}\.){3}[0-9]{1,3}\b' | grep -vE '127\.0\.0\.1|192\.0\.2\.|198\.51\.100\.|203\.0\.113\.'`
  测试里需要写 IP 时，只能用文档保留网段 `192.0.2.x`、`198.51.100.x`、`203.0.113.x`，这样检查不会误报。
- Dify 节点的 `inputs`、`process_data`、`execution_metadata`（以及对应的 `*_truncated`）一律不转发、不存储。
- 后端 JSON 接口沿用信封格式 `{"data": ..., "meta": {"source": "real", "as_of": ..., "note": null}}`（`app.core.envelope.envelope` 和 `app.api.deps.get_as_of`）；SSE 和文件下载接口除外。
- 错误响应用 FastAPI 的 `HTTPException(status, detail)`，`detail` 写中文。约定的取值：
  - 503 `未配置 Dify`
  - 401 `需要访问码`
  - 401 `访问码不正确`
  - 429 `尝试次数过多，请 10 分钟后再试`
  - 404 `文件不存在`
  - 502 `Dify：{原因}`
- Python 一律用 `backend/.venv/bin/python`（README 里的 `/opt/homebrew/bin/python3.12` 在这台机器上不存在）。后端测试命令：`cd backend && .venv/bin/python -m pytest -q`；前端：`cd frontend && pnpm test`，类型检查用 `pnpm exec vue-tsc --noEmit`。
- **报告中心不改**：`ReportsView.vue`、`ReportReader.vue`、`mock/reports.ts` 一行都不动。`frontend/src/mock/agent.ts` 必须保留，因为报告中心引用了其中的 `STAGES` 和 `SCENARIOS`。
- 工作台不读 `useAppStore().demoMode`，始终走真实 Dify；Dify 出错时不回退到演示剧本。
- 界面文案一律用简体中文。颜色和间距只用 `frontend/src/theme/tokens.css` 里的变量（`--ink`、`--ink-2`、`--ink-3`、`--line`、`--line-soft`、`--track`、`--alert`、`--watch`、`--real-fg`、`--real-bg`、`--radius` 等）。
- 节点输出每个字段最多 4000 字符，超出时截断并加后缀 `…（已截断）`。
- 访问凭证 Cookie 名 `yq_agent`，有效期 30 天；同一 IP 在 10 分钟内输错 5 次，锁定 10 分钟。
- 文件签名链接在后端缓存 240 秒；`/api/agent/parameters` 缓存 600 秒。

## Review Focus

1. **运行中途 Dify 断连或超时**：回答气泡应显示错误和「重试」；仍在运行的节点标为失败；执行过程照样存下来，状态为 failed。测试：Task 5 `test_midstream_read_error_emits_error_end_and_saves_failed_trace`。
2. **回答刚流出来、Dify 还没把消息存好时，浏览器就去加载趋势图或下载 Word**：后端应直接用流里拿到的签名链接取文件，不依赖历史消息接口。测试：Task 7 `test_file_served_from_stream_cache_without_messages_call`。
3. **缓存的签名链接已经过期（Dify 返回 403）**：后端应丢掉这条缓存，通过历史消息接口重新取签名后再下载，专家无感知。测试：Task 7 `test_expired_cached_url_falls_back_to_messages`。
4. **Dify 对话名称为空**（Dify 起名是异步的，或者起名失败）：左栏应显示这次对话的第一个问题；本地也没有记录时显示「新对话」。测试：Task 7 `test_conversation_name_falls_back_to_first_query`。
5. **对外网暴力试访问码，并伪造 `X-Forwarded-For` 的前几段**：限流按最右侧那一段（即反向代理追加的真实 IP）计数；锁定期间即使输入正确的访问码也返回 429。测试：Task 6 `test_lockout_uses_rightmost_forwarded_ip`、`test_correct_code_rejected_while_locked`。

---

### Task 1: 分支、配置项与脱敏后的录制夹具

**Files:**
- Modify: `.gitignore`、`.env.example`、`backend/app/core/config.py`、`backend/tests/conftest.py`（`client` fixture）
- Create: `scripts/sanitize_dify_sse.py`、`backend/tests/fixtures/dify/chat_ok.sse`、`backend/tests/fixtures/dify/chat_stopped.sse`、`backend/tests/fixtures/dify/messages.json`、`backend/tests/dify_fixtures.py`、`backend/tests/test_dify_fixtures.py`
- 本地（不提交）：仓库根目录的 `.env`

**Interfaces:**
- Produces：
  - `Settings` 新增字段：`dify_base_url: str = ""`、`dify_api_key: str = ""`、`dify_user: str = "yuqing-platform"`、`agent_db_path: str = "backend/agent.db"`（与 `local_db_path` 一样转成绝对路径）、`agent_access_code: str = ""`、`agent_session_secret: str = ""`
  - `tests/dify_fixtures.py`：`FIXTURES: Path`、`sse_bytes(name: str) -> bytes`、`load_events(name: str) -> list[dict]`（只解析 `data:` 行）、`ORIGIN = "http://dify.example"`、`BASE_URL = "http://dify.example/v1"`

- [ ] **Step 1: 建分支，提交已有的 vite 改动和设计、计划文档**

```bash
git switch -c feat/agent-dify
git add frontend/vite.config.ts && git commit -m "chore(frontend): 代理目标可用 API_TARGET 覆盖"
git add docs/superpowers/specs/2026-12-11-agent-dify-chatflow-design.md docs/superpowers/plans/2026-12-11-agent-dify-chatflow.md
git commit -m "docs: 智能体工作台接入 Dify Chatflow 设计与实施计划"
```

- [ ] **Step 2: 写 `scripts/sanitize_dify_sse.py IN OUT`**

逐行处理：`data:` 行或整份 `.json` 文件解析成 JSON 后递归清洗，其他行原样输出。清洗规则：
- 删除键 `inputs`、`process_data`、`execution_metadata`、`inputs_truncated`、`process_data_truncated`。
- 字符串中，`http(s)://主机[:端口]` 后面紧跟 `/files/tools/` 的换成 `http://dify.example`，其余主机一律换成 `http://svc.example`。
- 签名参数替换：`timestamp=\d+` 换成 `timestamp=1`，`nonce=[0-9a-f]+` 换成 `nonce=0`，`sign=[^&)"\s\\]+` 换成 `sign=x`。
- 密钥替换：`X-API-Key: \S+` 换成 `X-API-Key: ***`，`app-[A-Za-z0-9]{16,}` 换成 `app-***`。

JSON 重新输出时用 `ensure_ascii=False`。脚本里不得写任何真实地址。

- [ ] **Step 3: 生成夹具**

```bash
cd /Users/linhongyan/Projects/llm_public_opinion && mkdir -p backend/tests/fixtures/dify
for p in "run1.sse chat_ok.sse" "stop.sse chat_stopped.sse" "msgs.json messages.json"; do set -- $p
  backend/.venv/bin/python -I scripts/sanitize_dify_sse.py /tmp/dify-probe/$1 backend/tests/fixtures/dify/$2; done
```

- [ ] **Step 4: 写测试 `backend/tests/test_dify_fixtures.py::test_fixtures_contain_no_secrets_or_real_hosts`**

对三个夹具逐一断言：
- 不含 `process_data`；
- `re.search(r'app-[A-Za-z0-9]{16,}')` 为空；
- `re.search(r'(?i)x-api-key:\s*[0-9a-f]{8,}')` 为空；
- 不含 IPv4 字面量（`\b(\d{1,3}\.){3}\d{1,3}\b`）；
- `re.findall(r'https?://([^/\s"\'\\)]+)')` 得到的主机全部属于 `{"dify.example", "svc.example"}`。

另外写 `test_fixture_shapes`，断言：
- `chat_ok.sse` 第一个事件是 `workflow_started`，共有 17 个 `node_finished`，有 `message_end`；
- `chat_stopped.sse` 最后一个事件是 `workflow_finished`，其 `data.status == "stopped"`。

- [ ] **Step 5: 跑测试，确认通过**

Run: `cd backend && .venv/bin/python -m pytest tests/test_dify_fixtures.py -q`，Expected：2 passed

- [ ] **Step 6: 配置项**

- 在 `Settings` 里加上面列出的字段，并扩展现有的 `_absolute` 校验器，让它同时作用于 `agent_db_path`。
- `.env.example` 追加以下 6 个空项（`DIFY_USER=yuqing-platform`、`AGENT_DB_PATH=backend/agent.db` 带默认值），每项配一行中文注释：
  - `DIFY_BASE_URL=`
  - `DIFY_API_KEY=`
  - `DIFY_USER=yuqing-platform`
  - `AGENT_DB_PATH=backend/agent.db`
  - `AGENT_ACCESS_CODE=`
  - `AGENT_SESSION_SECRET=`
- `.gitignore` 加一行 `backend/agent.db*`。
- 修改 `conftest.py` 里的 `client` fixture：显式传 `agent_db_path=str(tmp_path / "agent.db")`、`dify_base_url=""`、`agent_access_code=""`，避免测试读到本机 `.env` 或在仓库里生成 `agent.db`。fixture 需要新增 `tmp_path` 参数。

- [ ] **Step 7: 本机 `.env` 填入真实值（不提交）**

追加 `DIFY_BASE_URL`（用户提供的地址，带 `/v1`）和 `DIFY_API_KEY`（用户提供的密钥）。确认 `git status --short` 里没有 `.env`。

- [ ] **Step 8: 跑全部后端测试并提交**

Run: `cd backend && .venv/bin/python -m pytest -q`，Expected：全部通过（58 个）。执行 Global Constraints 里的提交前检查，然后：

```bash
git add .gitignore .env.example scripts/sanitize_dify_sse.py backend/app/core/config.py backend/tests/conftest.py backend/tests/dify_fixtures.py backend/tests/test_dify_fixtures.py backend/tests/fixtures/dify
git commit -m "feat(agent): Dify 配置项与脱敏录制夹具"
```

---

### Task 2: 链接改写与节点输出清洗（`app/dify/sanitize.py`）

**Files:**
- Create: `backend/app/dify/__init__.py`、`backend/app/dify/sanitize.py`、`backend/tests/test_dify_sanitize.py`

**Interfaces:**
- Produces：
  - `dify_origin(base_url: str) -> str`：例如 `"http://h:8/v1"` 返回 `"http://h:8"`
  - `file_proxy_url(cid: str, mid: str, file_id: str) -> str`：返回 `/api/agent/files/{cid}/{mid}/{file_id}`
  - `extract_file_links(text: str, origin: str) -> dict[str, str]`：返回 `{file_id: 完整签名链接}`
  - `rewrite_file_links(text: str, origin: str, cid: str, mid: str) -> str`
  - `clean_outputs(outputs: dict | None, origin: str, cid: str, mid: str) -> dict[str, str]`
  - `map_files(files: list[dict] | None, cid: str, mid: str) -> list[dict]`：返回 `AgentFile` 列表，每项包含 `{id, filename, type, mime_type, size, url}`。流式事件的文件用 `related_id` 作为 id，历史消息的文件用 `upload_file_id`
  - `REDACTED = "***"`、`MAX_FIELD_CHARS = 4000`、`TRUNCATED_SUFFIX = "…（已截断）"`

- [ ] **Step 1: 写失败测试**

```python
O = "http://dify.example"
URL = f"{O}/files/tools/cb9b3aaa-9f1a-4939-996c-beebf5bfc60c.png?timestamp=1&nonce=0&sign=x"

def test_rewrite_and_extract_file_links():
    md = f"图：\n![a.png]({URL})\n外链 http://other.example/files/tools/x.png 不动"
    out = rewrite_file_links(md, O, "c1", "m1")
    assert "![a.png](/api/agent/files/c1/m1/cb9b3aaa-9f1a-4939-996c-beebf5bfc60c)" in out
    assert "dify.example" not in out and "http://other.example/files/tools/x.png" in out
    assert extract_file_links(md, O) == {"cb9b3aaa-9f1a-4939-996c-beebf5bfc60c": URL}

def test_clean_outputs_redacts_keys_and_header_lines():
    out = clean_outputs({"api_key": "s1", "access_token": "s2", "keyword": "流感", "total_tokens": 9,
                         "headers": {"x-api-key": "s3", "content-type": "a/b"},
                         "raw": "POST /q HTTP/1.1\r\nX-API-Key: abc123\r\nAuthorization: Bearer zzz\r\n"}, O, "c", "m")
    assert out["api_key"] == out["access_token"] == "***"
    assert out["keyword"] == "流感" and out["total_tokens"] == "9"
    assert '"x-api-key": "***"' in out["headers"] and "a/b" in out["headers"]
    assert "abc123" not in out["raw"] and "zzz" not in out["raw"]

def test_clean_outputs_drops_usage_and_empty_truncates_long():
    out = clean_outputs({"usage": {"total_tokens": 1}, "reasoning_content": "", "text": "字" * 4100}, O, "c", "m")
    assert set(out) == {"text"}
    assert out["text"].endswith("…（已截断）") and len(out["text"]) == 4000 + len("…（已截断）")

def test_clean_outputs_rewrites_links_inside_values():
    assert "/api/agent/files/c/m/" in clean_outputs({"answer": f"![x]({URL})"}, O, "c", "m")["answer"]

def test_map_files_stream_and_history_shapes():
    s = map_files([{"related_id": "f1", "filename": "a.docx", "type": "document", "mime_type": "x", "size": 5, "url": URL}], "c", "m")
    h = map_files([{"upload_file_id": "f1", "filename": "a.docx", "type": "document", "mime_type": "x", "size": 5, "url": URL}], "c", "m")
    assert s == h == [{"id": "f1", "filename": "a.docx", "type": "document", "mime_type": "x", "size": 5, "url": "/api/agent/files/c/m/f1"}]
```

- [ ] **Step 2: 运行，确认失败**

Run: `cd backend && .venv/bin/python -m pytest tests/test_dify_sanitize.py -q`，Expected：ImportError

- [ ] **Step 3: 实现 `sanitize.py`**

**键名是否敏感**的判断：把键名按非字母数字字符和驼峰拆成小写单词，只要出现以下任一单词就整值替换成 `***`：`key`、`apikey`、`secret`、`password`、`passwd`、`authorization`、`auth`、`token`。注意 `tokens`、`keyword` 都不算命中。判断要递归作用于嵌套的 dict。

**字符串内容的替换**：
- 正则 `(?im)^(\s*(?:x-api-key|api-key|authorization)\s*:\s*).+$` 替换成 `\1***`；
- `Bearer\s+\S+` 替换成 `Bearer ***`；
- `app-[A-Za-z0-9]{16,}` 替换成 `app-***`。

**丢弃的字段**：`usage`，以及值为 `None`、空字符串、空列表或空 dict 的字段。

**转换顺序**：dict 和 list 用 `json.dumps(ensure_ascii=False)` 转成字符串，其余用 `str()`；然后改写链接，再脱敏，最后截断。

**链接匹配**：正则为 `re.escape(origin) + r"/files/tools/([0-9a-f-]{36})\.[A-Za-z0-9]+(?:\?[^)\s\"']*)?"`。

- [ ] **Step 4: 运行，确认通过**

Run: 同 Step 2，Expected：5 passed

- [ ] **Step 5: 提交**

```bash
git add backend/app/dify backend/tests/test_dify_sanitize.py && git commit -m "feat(agent): Dify 文件链接改写与节点输出脱敏"
```

---

### Task 3: 事件整理（`app/dify/normalize.py`）

**Files:**
- Create: `backend/app/dify/normalize.py`、`backend/tests/test_dify_normalize.py`

**Interfaces:**
- Consumes：Task 2 的全部函数
- Produces：`class RunState`
  - 构造：`__init__(self, origin: str, query: str)`
  - 属性：
    - `meta: dict`，包含 `conversation_id`、`message_id`、`task_id`、`workflow_run_id`，尚未收到时为空
    - `nodes: list[dict]`，按开始顺序排列
    - `answer: str`，未改写的原文
    - `files: list[dict]`，`AgentFile` 列表
    - `status: str`，取值为 `running`、`succeeded`、`stopped`、`failed`
    - `error: str | None`
    - `total_tokens: int`
    - `elapsed_s: float | None`
    - `signed_urls: dict[str, tuple[str, str]]`，结构为 `{file_id: (签名链接, 文件名)}`
    - `done: bool`
  - 方法：
    - `feed(self, raw: dict) -> list[tuple[str, dict]]`：输入一条 Dify 原始事件，返回要发给前端的 `(事件名, 数据)` 列表
    - `fail(self, message: str) -> list[tuple[str, dict]]`：依次产出仍在运行节点的 `node` 更新（状态为 failed）、`("error", {"message"})`、`end`
    - `trace_record(self) -> dict`：包含 `message_id`、`conversation_id`、`workflow_run_id`、`query`、`status`、`elapsed_s`、`total_tokens`、`nodes`、`created_at`（ISO 字符串）
  - 前端事件的数据格式见设计 §5.2：
    - `node`：`{id, node_id, title, node_type, index, status, elapsed_s, progress, tokens, outputs, error}`
    - `end`：`{status, conversation_id, message_id, answer, files, total_tokens, elapsed_s, error}`

- [ ] **Step 1: 写失败测试**（用 `tests.dify_fixtures.load_events`，`ORIGIN`）

```python
def run(name):
    st = RunState(ORIGIN, "q"); out = []
    for e in load_events(name): out += st.feed(e)
    return st, out

def test_ok_run_event_sequence():
    st, out = run("chat_ok.sse")
    names = [n for n, _ in out]
    assert names[0] == "meta" and names[-1] == "end" and names.count("end") == 1
    assert names.count("node") == 34 and names.count("answer") == 5
    end = out[-1][1]
    assert end["status"] == "succeeded" and end["total_tokens"] == 3461
    assert [f["type"] for f in end["files"]] == ["image", "document"]
    assert all(f["url"].startswith(f"/api/agent/files/{end['conversation_id']}/{end['message_id']}/") for f in end["files"])
    assert "dify.example" not in end["answer"] and "/api/agent/files/" in end["answer"]
    assert st.done and len(st.signed_urls) == 2

def test_ok_run_trace_contents():
    st, _ = run("chat_ok.sse")
    rec = st.trace_record()
    assert len(rec["nodes"]) == 17 and all(n["status"] == "succeeded" for n in rec["nodes"])
    by = {n["title"]: n for n in rec["nodes"]}
    assert by["识别地区、年度/月度与追问"]["tokens"] == 959 and by["识别地区、年度/月度与追问"]["node_type"] == "llm"
    assert by["准备受控查询参数"]["progress"] == "正在查询多个地区的声量并比较数据覆盖情况。"
    dumped = json.dumps(rec, ensure_ascii=False)
    assert "process_data" not in dumped and "dify.example" not in dumped

def test_stopped_run_marks_running_node_stopped():
    st, out = run("chat_stopped.sse")
    assert out[-1] == ("end", out[-1][1]) and out[-1][1]["status"] == "stopped" and out[-1][1]["files"] == []
    assert [n["status"] for n in st.nodes] == ["succeeded", "succeeded", "stopped"]
    assert st.nodes[-1]["title"] == "识别地区、年度/月度与追问"

def test_dify_error_event_and_unknown_events():
    st = RunState(ORIGIN, "q")
    first = load_events("chat_ok.sse")[:3]
    for e in first: st.feed(e)
    assert st.feed({"event": "ping"}) == [] and st.feed({"event": "agent_log", "data": {}}) == []
    out = st.feed({"event": "error", "message": "模型超时", "code": "x", "status": 500, **{k: first[0][k] for k in ("conversation_id", "message_id", "task_id")}})
    assert [n for n, _ in out][-2:] == ["error", "end"] and out[-1][1]["status"] == "failed" and out[-1][1]["error"] == "模型超时"
    assert st.nodes[-1]["status"] == "failed"

def test_message_replace_and_failed_workflow():
    st = RunState(ORIGIN, "q"); evs = load_events("chat_ok.sse")
    st.feed(evs[0])
    assert st.feed({**evs[0], "event": "message_replace", "answer": "新"}) == [("answer_replace", {"text": "新"})]
    out = st.feed({**evs[0], "event": "workflow_finished", "data": {"status": "failed", "error": "节点报错", "elapsed_time": 1.0, "total_tokens": 0}})
    assert out[-1][1]["status"] == "failed" and out[-1][1]["error"] == "节点报错"
```

- [ ] **Step 2: 运行，确认失败**

Run: `cd backend && .venv/bin/python -m pytest tests/test_dify_normalize.py -q`，Expected：ImportError

- [ ] **Step 3: 实现 `RunState`**

**通用规则**
- 第一个带 `message_id` 的事件写入 `meta`，并产出 `meta` 事件。
- `done` 之后收到的事件一律忽略。

**节点**
- `node_started`：追加一个节点，状态为 running，产出 `node`。
- `node_finished`：按 `data.id` 找到节点并更新，产出 `node`。各字段的来源：
  - `tokens` 取 `outputs.usage.total_tokens`；
  - `progress` 取 `outputs.progress`，只在它是字符串时才取；
  - `outputs` 是 `clean_outputs(...)` 的结果；
  - `error` 取 `data.error`。

**回答**
- `message`：先用 `extract_file_links` 把文件 id 和链接存进 `signed_urls`（文件名先留空），再追加原文，产出 `answer`，内容是改写后的片段。
- `message_replace`：同样处理，但产出 `answer_replace`。

**结束**
- `message_end`：记下 `files` 和 `usage.total_tokens`，用带文件名的 `files` 补全 `signed_urls`。不产出事件。
- `workflow_finished`：
  1. 状态取自 `data.status`；
  2. 把仍在运行的节点设为相同状态（stopped 或 failed），并产出这些节点的 `node` 更新；
  3. 产出 `end`，其中 `answer` 是对全文做 `rewrite_file_links` 的结果，`files` 是 `map_files` 的结果；
  4. 把 `done` 置为 True。
- `error` 事件：转给 `fail(message)` 处理。

- [ ] **Step 4: 运行，确认通过**

Run: 同 Step 2，Expected：5 passed

- [ ] **Step 5: 提交**

```bash
git add backend/app/dify/normalize.py backend/tests/test_dify_normalize.py && git commit -m "feat(agent): Dify 流式事件整理"
```

---

### Task 4: Dify 客户端（`app/dify/client.py`）与测试用假 Dify

**Files:**
- Create: `backend/app/dify/client.py`、`backend/tests/test_dify_client.py`
- Modify: `backend/tests/dify_fixtures.py`（新增 `FakeDify`）

**Interfaces:**
- Produces：
  - `class DifyError(Exception)`：属性 `status: int`、`message: str`
  - `class DifyClient`
    - 构造：`__init__(self, base_url: str, api_key: str, user: str, transport: httpx.AsyncBaseTransport | None = None)`
    - 属性：
      - `configured: bool`，`base_url` 和 `api_key` 都不为空时为 True
      - `origin: str`
    - 方法：
      - `async parameters(self) -> dict`
      - `async conversations(self, last_id: str | None = None, limit: int = 20) -> dict`
      - `async messages(self, conversation_id: str, first_id: str | None = None, limit: int = 100) -> dict`
      - `stream_chat(self, query: str, conversation_id: str | None) -> AsyncIterator[dict]`：async generator，逐个产出解析后的 Dify 事件 JSON
      - `async stop(self, task_id: str) -> None`
      - `async feedback(self, message_id: str, rating: str | None, content: str | None) -> None`
      - `async open_file(self, url: str) -> httpx.Response`：以流式模式打开，调用方负责 `aclose()`；非 2xx 时抛 `DifyError`
      - `async aclose(self) -> None`
  - `tests/dify_fixtures.py`：`class FakeDify`
    - 构造：`__init__(self, chat_fixture: str = "chat_ok.sse")`
    - 属性 `calls: list[httpx.Request]`
    - 可调属性：
      - `file_status: dict[str, int]`，按文件 id 指定状态码，默认 200；
      - `conversations_page: dict`，默认只有一条对话：id 取 `messages.json` 里的 `conversation_id`，name 为「广东湖北26年声量对比」，`has_more` 为 false；
      - `messages_pages: list[dict]`，默认是 `[messages.json]`
    - `transport -> httpx.MockTransport`
    - 路由：
      - `GET /v1/parameters`：返回固定的开场白和 3 个示例问题
      - `GET /v1/conversations`：返回 `conversations_page`
      - `GET /v1/messages`：按调用顺序依次返回 `messages_pages` 中的页，用完后重复最后一页
      - `POST /v1/chat-messages`：返回夹具字节，`content-type: text/event-stream`
      - `POST /v1/chat-messages/{tid}/stop`
      - `POST /v1/messages/{mid}/feedbacks`
      - `GET /files/tools/{id}.{ext}`：按 `file_status` 返回 `b"PNGDATA"` 或对应的错误码

- [ ] **Step 1: 写失败测试**

```python
async def test_requests_carry_key_and_user():
    fake = FakeDify(); c = DifyClient(BASE_URL, "test-key", "u1", fake.transport)
    await c.conversations(limit=5)
    r = fake.calls[-1]
    assert r.headers["authorization"] == "Bearer test-key" and r.url.params["user"] == "u1" and r.url.params["limit"] == "5"

async def test_stream_chat_parses_data_lines_and_skips_ping():
    fake = FakeDify(); c = DifyClient(BASE_URL, "k", "u", fake.transport)
    evs = [e async for e in c.stream_chat("问", None)]
    assert evs[0]["event"] == "workflow_started" and evs[-1]["event"] == "workflow_finished"
    body = json.loads(fake.calls[-1].content)
    assert body == {"inputs": {}, "query": "问", "response_mode": "streaming", "user": "u", "conversation_id": ""}

async def test_http_error_becomes_dify_error():
    c = DifyClient(BASE_URL, "k", "u", httpx.MockTransport(lambda r: httpx.Response(404, json={"message": "Conversation Not Exists."})))
    with pytest.raises(DifyError) as e: await c.messages("nope")
    assert e.value.status == 404 and e.value.message == "Conversation Not Exists."

async def test_connect_error_becomes_502():
    def boom(r): raise httpx.ConnectError("x")
    c = DifyClient(BASE_URL, "k", "u", httpx.MockTransport(boom))
    with pytest.raises(DifyError) as e: await c.parameters()
    assert e.value.status == 502 and "无法连接 Dify" in e.value.message

async def test_stop_and_feedback_bodies():
    fake = FakeDify(); c = DifyClient(BASE_URL, "k", "u", fake.transport)
    await c.stop("t1"); await c.feedback("m1", "dislike", "表格缺列")
    assert fake.calls[-2].url.path == "/v1/chat-messages/t1/stop" and json.loads(fake.calls[-2].content) == {"user": "u"}
    assert json.loads(fake.calls[-1].content) == {"rating": "dislike", "user": "u", "content": "表格缺列"}
```

用 pytest-asyncio 的话，需要在 `requirements.txt` 加 `pytest-asyncio` 并在 `pytest.ini` 设 `asyncio_mode = auto`；也可以用 `anyio` 的 `@pytest.mark.anyio`（FastAPI 已带 anyio）。由实现者选一种，全计划统一使用。

- [ ] **Step 2: 运行，确认失败**

Run: `cd backend && .venv/bin/python -m pytest tests/test_dify_client.py -q`，Expected：ImportError

- [ ] **Step 3: 实现 `DifyClient`**

- 使用 `httpx.AsyncClient(base_url=base_url, transport=transport, timeout=httpx.Timeout(15.0, read=300.0))`。
- 文件链接是绝对 URL，用同一个 client 请求，不带 `Authorization`（签名链接本身就是凭证）。
- 新建对话时 `conversation_id` 传空字符串。
- 非 2xx 响应抛 `DifyError(状态码, body.message 或 text 的前 200 字符)`。
- 任何 `httpx.HTTPError` 抛 `DifyError(502, f"无法连接 Dify：{type(e).__name__}")`。
- `stream_chat` 用 `client.stream("POST", "/chat-messages", ...)` 加 `aiter_lines()`：
  - 只解析以 `data:` 开头的行；
  - `event` 为 `ping` 的事件跳过；
  - 流读到一半时出现的 `httpx.HTTPError` 同样转成 `DifyError(502, …)`。

- [ ] **Step 4: 运行，确认通过**

Run: 同 Step 2，Expected：5 passed

- [ ] **Step 5: 提交**

```bash
git add backend/app/dify/client.py backend/tests/test_dify_client.py backend/tests/dify_fixtures.py backend/requirements.txt backend/pytest.ini
git commit -m "feat(agent): Dify 异步客户端"
```

---

### Task 5: 执行过程存储与后台运行（`store.py`、`runner.py`）

**Files:**
- Create: `backend/app/dify/store.py`、`backend/app/dify/runner.py`、`backend/tests/test_dify_runner.py`

**Interfaces:**
- Consumes：`DifyClient`、`DifyError`（Task 4），`RunState`（Task 3），`app.store.db.make_engine`
- Produces：
  - `store.py`：
    - `agent_metadata`
    - 表 `agent_trace`，字段为 `message_id`（主键）、`conversation_id`（建索引）、`workflow_run_id`、`query`、`status`、`elapsed_s`、`total_tokens`、`nodes_json`、`created_at`
    - `make_agent_engine(path: str) -> Engine`：建表
    - `save_trace(engine: Engine, rec: dict) -> None`：按 `message_id` upsert
    - `load_traces(engine: Engine, message_ids: list[str]) -> dict[str, dict]`：返回的 `rec` 里 `nodes` 已解析为 list
    - `first_queries(engine: Engine, conversation_ids: list[str]) -> dict[str, str]`：每个对话 `created_at` 最早的那条 `query`
  - `runner.py`：
    - `class FileUrlCache`
      - 构造：`__init__(self, ttl_s: float = 240)`
      - 方法：
        - `put(self, file_id: str, url: str, filename: str = "", now: float | None = None) -> None`
        - `get(self, file_id: str, now: float | None = None) -> tuple[str, str] | None`：返回 `(url, filename)`
        - `drop(self, file_id: str) -> None`
    - `async run_chat(dify, engine, cache, query: str, conversation_id: str | None, emit: Callable[[str, dict], None]) -> RunState`
    - `start_chat(dify, engine, cache, tasks: set[asyncio.Task], query: str, conversation_id: str | None) -> asyncio.Queue`：队列里依次是 `(name, data)`，最后放入 `None` 表示结束

- [ ] **Step 1: 写失败测试**

```python
async def test_run_saves_trace_and_caches_urls(tmp_path):
    eng = make_agent_engine(str(tmp_path / "a.db")); cache = FileUrlCache(); out = []
    st = await run_chat(DifyClient(BASE_URL, "k", "u", FakeDify().transport), eng, cache, "问", None, lambda n, d: out.append(n))
    rec = load_traces(eng, [st.meta["message_id"]])[st.meta["message_id"]]
    assert rec["status"] == "succeeded" and len(rec["nodes"]) == 17 and rec["query"] == "问"
    assert all(cache.get(fid) for fid in st.signed_urls) and out[-1] == "end"

async def test_run_completes_and_saves_when_consumer_gone(tmp_path):
    eng = make_agent_engine(str(tmp_path / "a.db")); tasks = set()
    q = start_chat(DifyClient(BASE_URL, "k", "u", FakeDify().transport), eng, FileUrlCache(), tasks, "问", None)
    first = await q.get()          # 只读一条就“断开”
    assert first[0] == "meta"
    await asyncio.gather(*tasks)
    assert load_traces(eng, [first[1]["message_id"]])[first[1]["message_id"]]["status"] == "succeeded" and not tasks

async def test_midstream_read_error_emits_error_end_and_saves_failed_trace(tmp_path):
    # 传输层先吐出 chat_ok.sse 的前 6 个事件，然后抛 httpx.ReadError
    eng = make_agent_engine(str(tmp_path / "a.db")); out = []
    st = await run_chat(DifyClient(BASE_URL, "k", "u", broken_transport(after_events=6)), eng, FileUrlCache(), "问", None, lambda n, d: out.append((n, d)))
    assert [n for n, _ in out][-2:] == ["error", "end"] and out[-1][1]["status"] == "failed"
    rec = load_traces(eng, [st.meta["message_id"]])[st.meta["message_id"]]
    assert rec["status"] == "failed" and rec["nodes"][-1]["status"] == "failed"

async def test_error_before_any_event_emits_error_end_without_saving(tmp_path):
    eng = make_agent_engine(str(tmp_path / "a.db")); out = []
    t = httpx.MockTransport(lambda r: httpx.Response(404, json={"message": "Conversation Not Exists."}))
    await run_chat(DifyClient(BASE_URL, "k", "u", t), eng, FileUrlCache(), "问", "bad", lambda n, d: out.append((n, d)))
    assert out[0] == ("error", {"message": "Dify：Conversation Not Exists."}) and out[1][1]["status"] == "failed"

def test_first_queries_and_cache_ttl(tmp_path): ...
# 断言 first_queries 返回较早那条的 query；FileUrlCache 在 now 超过 put 时间加 240 秒后返回 None
```

`broken_transport(after_events)` 写在 `tests/dify_fixtures.py` 里：返回一个 `httpx.MockTransport`，其响应的 `stream` 是一个自定义的 `httpx.AsyncByteStream`，先输出前 N 个事件的字节，再 `raise httpx.ReadError("boom")`。

- [ ] **Step 2: 运行，确认失败**

Run: `cd backend && .venv/bin/python -m pytest tests/test_dify_runner.py -q`，Expected：ImportError

- [ ] **Step 3: 实现**

**`run_chat`**
1. 遍历 `dify.stream_chat`，每个原始事件交给 `state.feed`；
2. 每次 feed 之后，把 `state.signed_urls` 里新出现的链接写进 cache，再逐条 `emit` 产出的事件；
3. 捕获 `DifyError` 时，`emit` 出 `state.fail(f"Dify：{e.message}")` 的结果；
4. 流正常结束但状态仍不是 `done` 时，按 `fail("Dify 连接意外结束")` 处理；
5. 在 `finally` 里，只要 `state.meta` 有 `message_id`，就调用 `save_trace`。

`state.fail` 在 `meta` 为空时也要能产出 `error` 和 `end`，此时 `end` 里的 `conversation_id` 和 `message_id` 都是 `None`。

**`start_chat`**：创建 `asyncio.Queue` 和 `asyncio.create_task(...)`，把 task 加进 `tasks`，并用 `add_done_callback(tasks.discard)` 在完成后移除；task 结束时往队列放入 `None`。

- [ ] **Step 4: 运行，确认通过**

Run: 同 Step 2，Expected：5 passed

- [ ] **Step 5: 提交**

```bash
git add backend/app/dify/store.py backend/app/dify/runner.py backend/tests/test_dify_runner.py backend/tests/dify_fixtures.py
git commit -m "feat(agent): 后台运行与执行过程存储"
```

---

### Task 6: 访问码（`app/dify/auth.py` 与认证接口）

**Files:**
- Create: `backend/app/dify/auth.py`、`backend/app/api/agent.py`（本任务先写认证部分）、`backend/tests/test_agent_auth.py`
- Modify: `backend/app/main.py`

**Interfaces:**
- Produces：
  - `auth.py`
    - 常量：`SESSION_COOKIE = "yq_agent"`、`SESSION_TTL_S = 30 * 24 * 3600`
    - `sign_session(secret: str, now: float) -> str`：格式为 `"{exp}.{hmac_sha256_hex}"`
    - `verify_session(secret: str, token: str | None, now: float) -> bool`
    - `class LoginLimiter`
      - 构造：`__init__(self, max_fail=5, window_s=600, lock_s=600)`
      - 方法：`locked(ip, now) -> bool`、`record_failure(ip, now) -> None`、`reset(ip) -> None`
    - `client_ip(request) -> str`：取 `X-Forwarded-For` 最右侧一段，没有时取 `request.client.host`
    - `is_https(request) -> bool`：`request.url.scheme` 或 `X-Forwarded-Proto` 为 `https` 时返回 True
    - `require_agent_access(request) -> None`：FastAPI 依赖
  - `app/api/agent.py`
    - `auth_router = APIRouter(prefix="/api/agent")`，不加访问依赖，包含：
      - `GET /auth`：返回 `{required: bool, ok: bool}`
      - `POST /auth`：请求体 `{code: str}`
      - `POST /logout`
    - `router = APIRouter(prefix="/api/agent", dependencies=[Depends(require_agent_access)])`：Task 7 往这里加业务接口
  - `create_app` 中设置：
    - `app.state.login_limiter = LoginLimiter()`
    - `app.state.session_secret`：取 `settings.agent_session_secret`，为空时用 `secrets.token_hex(32)`

- [ ] **Step 1: 写失败测试**

测试用 `TestClient`，app 由 `create_app(Settings(sync_enabled=False, local_db_path=…, agent_db_path=…, dify_base_url="", agent_access_code="暗号"))` 创建。为了能调用一个受保护的接口，本任务先临时加一个最小的 `GET /api/agent/ping`，到 Task 7 再删掉。

```python
def test_status_and_gate(c):
    assert c.get("/api/agent/auth").json()["data"] == {"required": True, "ok": False}
    assert c.get("/api/agent/ping").status_code == 401

def test_login_sets_cookie_then_access(c):
    r = c.post("/api/agent/auth", json={"code": "暗号"})
    assert r.status_code == 200 and "httponly" in r.headers["set-cookie"].lower() and "path=/api/agent" in r.headers["set-cookie"].lower()
    assert c.get("/api/agent/auth").json()["data"]["ok"] is True and c.get("/api/agent/ping").status_code == 200

def test_wrong_code_401_and_secure_cookie_behind_https(c):
    assert c.post("/api/agent/auth", json={"code": "错"}).json()["detail"] == "访问码不正确"
    r = c.post("/api/agent/auth", json={"code": "暗号"}, headers={"X-Forwarded-Proto": "https"})
    assert "secure" in r.headers["set-cookie"].lower()

def test_lockout_uses_rightmost_forwarded_ip(c):
    for i in range(5): c.post("/api/agent/auth", json={"code": "错"}, headers={"X-Forwarded-For": f"198.51.100.{i}, 203.0.113.4"})
    assert c.post("/api/agent/auth", json={"code": "错"}, headers={"X-Forwarded-For": "198.51.100.99, 203.0.113.4"}).status_code == 429
    assert c.post("/api/agent/auth", json={"code": "暗号"}, headers={"X-Forwarded-For": "203.0.113.5"}).status_code == 200

def test_correct_code_rejected_while_locked(c):
    h = {"X-Forwarded-For": "203.0.113.4"}
    for _ in range(5): c.post("/api/agent/auth", json={"code": "错"}, headers=h)
    r = c.post("/api/agent/auth", json={"code": "暗号"}, headers=h)
    assert r.status_code == 429 and r.json()["detail"] == "尝试次数过多，请 10 分钟后再试"

def test_no_code_configured_means_open(open_c):
    assert open_c.get("/api/agent/auth").json()["data"] == {"required": False, "ok": True}
    assert open_c.get("/api/agent/ping").status_code == 200

def test_session_expiry_and_tamper():
    t = sign_session("s", now=1000.0)
    assert verify_session("s", t, 1000.0 + SESSION_TTL_S - 1) and not verify_session("s", t, 1000.0 + SESSION_TTL_S + 1)
    assert not verify_session("s2", t, 1001.0) and not verify_session("s", t.replace(".", ".0"), 1001.0) and not verify_session("s", None, 1.0)
```

`logout` 的测试：调用后 cookie 被清除，再访问 `/api/agent/ping` 返回 401。

- [ ] **Step 2: 运行，确认失败**

Run: `cd backend && .venv/bin/python -m pytest tests/test_agent_auth.py -q`，Expected：ImportError 或 404

- [ ] **Step 3: 实现**

- 访问码比对用 `hmac.compare_digest`，比较的是两边 utf-8 编码后的 bytes。
- 先检查是否锁定，锁定时直接返回 429，不再比对访问码。
- 比对成功后调用 `reset(ip)`。
- Cookie 属性：`max_age=SESSION_TTL_S`、`httponly=True`、`samesite="lax"`、`path="/api/agent"`、`secure=is_https(request)`。
- 在 `create_app` 里 `include_router(auth_router)` 和 `include_router(router)`。

- [ ] **Step 4: 运行，确认通过，再跑全部后端测试**

Run: `cd backend && .venv/bin/python -m pytest -q`，Expected：全部通过

- [ ] **Step 5: 提交**

```bash
git add backend/app/dify/auth.py backend/app/api/agent.py backend/app/main.py backend/tests/test_agent_auth.py
git commit -m "feat(agent): 智能体接口统一访问码"
```

---

### Task 7: 智能体业务接口与应用装配

**Files:**
- Modify: `backend/app/api/agent.py`、`backend/app/main.py`
- Create: `backend/tests/test_agent_api.py`

**Interfaces:**
- Consumes：Task 2–6 的全部内容
- Produces：
  - `create_app(settings: Settings | None = None, dify_transport: httpx.AsyncBaseTransport | None = None) -> FastAPI`，并在 `app.state` 上挂：
    - `dify: DifyClient`
    - `agent_engine`
    - `file_cache: FileUrlCache`
    - `agent_tasks: set`
    - `params_cache: tuple[float, dict] | None`
  - lifespan 关闭时调用 `await dify.aclose()`
  - 接口（前端 Task 8 照此调用；JSON 接口都包在 `data` 里）：
    - `GET /api/agent/parameters` → `{opening_statement: str, suggested_questions: list[str]}`
    - `GET /api/agent/conversations?last_id=&limit=20` → `{items: [{id, name, updated_at}], has_more: bool}`，`limit` 取值 1 到 100
    - `GET /api/agent/conversations/{cid}/messages` → `{items: [{id, query, answer, files, feedback, created_at, trace}]}`
      - 按 `created_at` 升序；
      - `feedback` 取 `"like"`、`"dislike"` 或 `null`，来自 Dify 的 `feedback.rating`；
      - `trace` 取 `load_traces` 的结果，没有记录时为 `null`。
    - `POST /api/agent/chat`，请求体 `{query: str（1 到 2000 字）, conversation_id: str | null}` → `text/event-stream`
      - 每条格式为 `event: {name}\ndata: {json}\n\n`；
      - 响应头带 `Cache-Control: no-cache` 和 `X-Accel-Buffering: no`。
    - `POST /api/agent/stop`，请求体 `{task_id}` → `{ok: true}`
    - `POST /api/agent/messages/{mid}/feedback`，请求体 `{rating: "like" | "dislike" | null, content: str | null}` → `{ok: true}`
    - `GET /api/agent/files/{cid}/{mid}/{file_id}` → 文件流
  - 删除 Task 6 的临时 `/api/agent/ping`，把 Task 6 测试里对它的调用改成 `GET /api/agent/parameters`

- [ ] **Step 1: 写失败测试**

fixture `api(tmp_path, synced_engine)` 的构造：
- 用 `Settings(dify_base_url=BASE_URL, dify_api_key="k", dify_user="u", agent_access_code="", agent_db_path=…, local_db_path=…, sync_enabled=False)` 和 `dify_transport=fake.transport` 建 app；
- 返回 `(TestClient, fake)`。

```python
def test_not_configured_503(open_c):          # dify_base_url=""
    assert open_c.get("/api/agent/parameters").status_code == 503 and open_c.get("/api/agent/parameters").json()["detail"] == "未配置 Dify"

def test_parameters_cached(api):
    c, fake = api
    d = c.get("/api/agent/parameters").json()["data"]; c.get("/api/agent/parameters")
    assert d["suggested_questions"] and sum(r.url.path == "/v1/parameters" for r in fake.calls) == 1

def test_chat_stream_then_history_has_trace(api):
    c, fake = api
    with c.stream("POST", "/api/agent/chat", json={"query": "广东和湖北26年声量对比", "conversation_id": None}) as r:
        assert r.headers["x-accel-buffering"] == "no"
        text = "".join(r.iter_text())
    assert text.startswith("event: meta") and text.count("event: node") == 34 and "event: end" in text
    cid = json.loads(text.split("event: meta\ndata: ")[1].split("\n")[0])["conversation_id"]
    items = c.get(f"/api/agent/conversations/{cid}/messages").json()["data"]["items"]
    assert items[0]["trace"]["status"] == "succeeded" and "dify.example" not in items[0]["answer"]
    assert items[0]["files"][1]["url"].startswith(f"/api/agent/files/{cid}/")

def test_conversation_name_falls_back_to_first_query(api):
    # FakeDify 的对话列表返回两个对话：c1 的 name 为空，且本地有它的执行记录（query="那湖南呢"）；c2 的 name 也为空，本地没有记录
    ...
    assert [i["name"] for i in items] == ["那湖南呢", "新对话"]

def test_file_served_from_stream_cache_without_messages_call(api):
    c, fake = api
    # 先跑一次对话，填充 file_cache；然后清空 fake.calls
    r = c.get(png_url)
    assert r.status_code == 200 and r.content == b"PNGDATA" and r.headers["content-type"].startswith("image/")
    assert not any(x.url.path == "/v1/messages" for x in fake.calls)

def test_expired_cached_url_falls_back_to_messages(api):
    c, fake = api
    # 跑一次对话；把缓存中 docx 的链接对应的 file_status 设为 403，messages_pages 返回带新签名的同一个文件
    r = c.get(docx_url)
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"] and "filename*=UTF-8''" in r.headers["content-disposition"]
    assert any(x.url.path == "/v1/messages" for x in fake.calls)

def test_file_lookup_pages_with_first_id_and_404(api): ...
# 第一页里没有目标消息，has_more 为 true → 第二次请求带上 first_id（取第一页中最早那条的 id）；两页都没有 → 404，detail 为 "文件不存在"

def test_stop_feedback_and_dify_errors(api): ...
# stop 和 feedback 返回 {ok: true}，并转发到 Dify；Dify 返回 404 时接口也返回 404；Dify 连接失败时接口返回 502，detail 以 "Dify：" 开头

def test_chat_validates_query(api):
    c, _ = api
    assert c.post("/api/agent/chat", json={"query": "", "conversation_id": None}).status_code == 422
```

- [ ] **Step 2: 运行，确认失败**

Run: `cd backend && .venv/bin/python -m pytest tests/test_agent_api.py -q`，Expected：多数失败

- [ ] **Step 3: 实现**

**通用**
- 写一个依赖 `get_dify(request)`：未配置时抛 503。
- `DifyError` 的映射：`status` 为 400 或 404 时原样返回，其他状态一律 502；`detail` 都写成 `f"Dify：{message}"`。

**文件下载**的查找顺序：
1. 查 cache，命中则调用 `open_file`；
2. 如果 `open_file` 返回 403 或 404，就 `drop` 这条缓存，改走第 3 步；
3. 用 `messages(cid, first_id)` 按页往前查，最多 10 页，找到 `id == mid` 的那条消息，再在其中找 `upload_file_id == file_id` 的文件；找到后写入 cache，再调用 `open_file`；
4. 都找不到返回 404。

**下载响应**
- 用 `StreamingResponse(resp.aiter_bytes(), media_type=上游 content-type)`，并在 `BackgroundTask` 里关闭 `resp`。
- 图片用 `inline`，其他文件用 `attachment; filename*=UTF-8''{quote(filename)}`。

**对话名称**：`name.strip()` 为空时，取 `first_queries` 里这个对话的第一个问题；本地也没有记录时用 `"新对话"`。

- [ ] **Step 4: 运行，确认通过，再跑全部后端测试**

Run: `cd backend && .venv/bin/python -m pytest -q`，Expected：全部通过

- [ ] **Step 5: 用真实 Dify 冒烟**（需要本机 `.env` 已有 Dify 配置）

重启后端：先停掉旧的 8010 进程，再执行 `cd backend && .venv/bin/uvicorn app.main:app --port 8010`。然后：

```bash
curl -s localhost:8010/api/agent/parameters | head -c 300
curl -sN -X POST localhost:8010/api/agent/chat -H 'Content-Type: application/json' -d '{"query":"美国、英国有哪些时间段有声量数据？"}' | grep -c '^event: node'
```

Expected：第一条命令返回开场白；第二条输出的节点事件数大于 0，且流里出现 `event: end`。再用 `curl -o /tmp/r.docx` 下载 `end.files` 里的 docx，用 `file /tmp/r.docx` 检查，应显示 `Microsoft Word 2007+`。

- [ ] **Step 6: 提交**

```bash
git add backend/app/api/agent.py backend/app/main.py backend/tests/test_agent_api.py backend/tests/test_agent_auth.py
git commit -m "feat(agent): 智能体对话、历史、停止、反馈与文件下载接口"
```

---

### Task 8: 前端基础：API、SSE 解析、事件归并、Markdown 渲染、复制

**Files:**
- Modify: `frontend/package.json`（执行 `pnpm add markdown-it` 和 `pnpm add -D @types/markdown-it`）、`frontend/src/api/client.ts`
- Create: `frontend/src/api/agent.ts`、`frontend/src/agent/sse.ts`、`frontend/src/agent/trace.ts`、`frontend/src/agent/reducer.ts`、`frontend/src/agent/markdown.ts`、`frontend/src/agent/clipboard.ts`
- Test: `frontend/src/agent/__tests__/{sse,trace,reducer,markdown}.spec.ts`

**Interfaces:**
- Consumes：Task 7 的接口契约
- Produces：
  - `client.ts`：`apiPost<T>(path: string, body: unknown): Promise<Envelope<T>>`，错误处理与 `apiGet` 相同，都抛 `ApiError(status, detail)`
  - `api/agent.ts` 的类型：
    - `AgentFile`：`{id, filename, type, mime_type, size, url}`
    - `NodeStatus`：`'running' | 'succeeded' | 'failed' | 'stopped'`
    - `TraceNode`：`{id, node_id, title, node_type, index, status: NodeStatus, elapsed_s: number | null, progress?: string | null, tokens?: number | null, outputs: Record<string, string>, error?: string | null}`
    - `Trace`：`{message_id, conversation_id, workflow_run_id, query, status: 'running' | 'succeeded' | 'stopped' | 'failed', elapsed_s: number | null, total_tokens: number, nodes: TraceNode[], created_at: string}`
    - `AgentMessage`：`{id, query, answer, files: AgentFile[], feedback: 'like' | 'dislike' | null, created_at: number, trace: Trace | null}`
    - `Conversation`：`{id, name, updated_at: number}`
    - `ChatEnd`：`{status, conversation_id, message_id, answer, files, total_tokens, elapsed_s, error?}`
    - `ChatEvent`：按 `event` 区分的联合类型，取值为 `meta`、`node`、`answer`、`answer_replace`、`end`、`error`
  - `api/agent.ts` 的函数：
    - `agentApi`，包含：
      - `authStatus()`、`login(code)`、`logout()`
      - `parameters()`
      - `conversations(lastId?: string)`
      - `messages(cid)`
      - `stop(taskId)`
      - `feedback(mid, rating, content?)`
    - `streamChat(query: string, conversationId: string | null, signal: AbortSignal): AsyncGenerator<ChatEvent>`：非 2xx 时抛 `ApiError`
  - `sse.ts`：`parseSSE(body: ReadableStream<Uint8Array>): AsyncGenerator<{ event: string; data: string }>`
  - `trace.ts`：
    - `mergeNode(nodes: TraceNode[], n: TraceNode): TraceNode[]`
    - `typeLabel(t: string): string`
    - `formatOutput(v: string): { json: boolean; text: string }`
  - `reducer.ts`：
    - `UiTurn`：`{key, id: string | null, query, answer, files, feedback, status: 'running' | 'succeeded' | 'stopped' | 'failed', error: string | null, taskId: string | null, trace: Trace | null, progress: string | null, startedAt: number}`
    - `newTurn(query: string): UiTurn`
    - `turnFromMessage(m: AgentMessage): UiTurn`
    - `applyChatEvent(turn: UiTurn, ev: ChatEvent): void`：就地修改 `turn`
  - `markdown.ts`：
    - `renderAnswer(md: string, files: AgentFile[]): string`：返回 HTML
    - `answerPlainText(md: string): string`
    - `formatSize(bytes: number): string`
  - `clipboard.ts`：`copyText(text: string): Promise<boolean>`

- [ ] **Step 1: 写失败测试**

```ts
// sse.spec.ts
it('handles events split across chunks and multibyte boundaries', async () => {
  const bytes = new TextEncoder().encode('event: answer\ndata: {"text":"流感"}\n\nevent: end\r\ndata: {}\r\n\r\n')
  const chunks = [bytes.slice(0, 7), bytes.slice(7, 30), bytes.slice(30)]   // 30 落在“感”的 UTF-8 字节中间
  const out = []; for await (const e of parseSSE(streamOf(chunks))) out.push(e)
  expect(out).toEqual([{ event: 'answer', data: '{"text":"流感"}' }, { event: 'end', data: '{}' }])
})
// trace.spec.ts
it('merges by id keeping start order', () => {
  const a = node('a', 'running'), b = node('b', 'running')
  expect(mergeNode(mergeNode([a, b], node('a', 'succeeded')), node('c', 'running')).map((n) => `${n.id}:${n.status}`)).toEqual(['a:succeeded', 'b:running', 'c:running'])
})
it('labels', () => { expect([typeLabel('llm'), typeLabel('http-request'), typeLabel('if-else'), typeLabel('weird')]).toEqual(['大模型', '接口', '条件', 'weird']) })
it('pretty-prints json outputs only', () => {
  expect(formatOutput('{"a":1}')).toEqual({ json: true, text: '{\n  "a": 1\n}' })
  expect(formatOutput('广东：2185')).toEqual({ json: false, text: '广东：2185' })
})
// reducer.spec.ts
it('builds a turn from a stream', () => {
  const t = newTurn('问')
  applyChatEvent(t, { event: 'meta', data: { conversation_id: 'c', message_id: 'm', task_id: 't', workflow_run_id: 'w' } })
  applyChatEvent(t, { event: 'node', data: { ...node('n1', 'running'), progress: '正在查询' } })
  applyChatEvent(t, { event: 'answer', data: { text: '半' } })
  expect([t.id, t.taskId, t.progress, t.answer, t.trace!.nodes.length, t.status]).toEqual(['m', 't', '正在查询', '半', 1, 'running'])
  applyChatEvent(t, { event: 'end', data: { status: 'succeeded', conversation_id: 'c', message_id: 'm', answer: '全文', files: [FILE], total_tokens: 9, elapsed_s: 1.5 } })
  expect([t.answer, t.files.length, t.status, t.trace!.status, t.trace!.total_tokens]).toEqual(['全文', 1, 'succeeded', 'succeeded', 9])
})
it('error then end(failed) keeps the error message', () => { /* 先收到 error {message:'Dify：超时'}，再收到 end{status:'failed', error:null}，期望 t.error 为 'Dify：超时'、t.status 为 'failed' */ })
it('turnFromMessage keeps stored trace or null', () => { /* trace 为 null 时，turn.trace 也是 null，且 status 为 'succeeded' */ })
// markdown.spec.ts
const DOC = { id: 'f2', filename: '流感声量分析报告.docx', type: 'document', mime_type: 'x', size: 544303, url: '/api/agent/files/c/m/f2' }
it('renders document links as file cards and images inline', () => {
  const html = renderAnswer('| a | b |\n|---|---|\n| 1 | 2 |\n\n![p.png](/api/agent/files/c/m/f1)\n\n[流感声量分析报告.docx](/api/agent/files/c/m/f2)', [DOC])
  expect(html).toContain('<table'); expect(html).toContain('<img'); expect(html).toContain('class="file-card"')
  expect(html).toContain('531.5 KB'); expect(html).toContain('download')
})
it('renders plain answer without file cards and escapes html', () => {
  const html = renderAnswer('没有可分析的数据。<script>x</script>', [])
  expect(html).not.toContain('file-card'); expect(html).not.toContain('<script>')
})
it('plain text drops image/file lines and their label lines', () => {
  expect(answerPlainText('正文\n\n声量趋势图：\n![p](/api/agent/files/c/m/f1)\n\nWord 分析报告：\n[r.docx](/api/agent/files/c/m/f2)')).toBe('正文')
})
```

- [ ] **Step 2: 运行，确认失败**

Run: `cd frontend && pnpm test`，Expected：新增的 4 个 spec 失败

- [ ] **Step 3: 实现**

**markdown.ts**
- 用 `new MarkdownIt({ html: false, linkify: false })`。
- 覆盖 `table_open`、`image`、`link_open` 和 `link_close` 的渲染规则：
  - 表格加 `class="tbl"`；
  - 图片包一层 `<a target="_blank" rel="noopener">`；
  - 链接的 `href` 等于某个非图片文件的 `url` 时，渲染成 `<a class="file-card" href download>`，里面显示文件名和 `formatSize` 的结果，并丢弃原来的链接文字；
  - 其余链接加 `target="_blank" rel="noopener"`。
- `formatSize` 用 1024 进制，保留 1 位小数，单位为 `B`、`KB`、`MB`。
- `answerPlainText` 的处理：
  1. 删掉只有一个指向 `/api/agent/files/` 的图片或链接的行；
  2. 被删行之前、以 `：` 或 `:` 结尾的标签行也一起删掉；
  3. 把连续 3 个以上的换行压成 2 个，并 trim。

**sse.ts**：使用 `TextDecoder('utf-8')` 的 `{ stream: true }` 模式，统一换行为 `\n`，以空行作为事件分隔，多条 `data:` 行用 `\n` 拼接。

**streamChat**：用 `fetch(POST, { signal, headers: { 'Content-Type': 'application/json' } })`，对 `res.body` 调用 `parseSSE`，再把 `data` 用 `JSON.parse` 解析。

**clipboard.ts**
- 有 `navigator.clipboard` 且 `window.isSecureContext` 为真时，用 `writeText`。
- 否则创建一个隐藏的 `textarea`，`select()` 后执行 `document.execCommand('copy')`，成功返回 true。

- [ ] **Step 4: 运行，确认通过，再做类型检查**

Run: `cd frontend && pnpm test && pnpm exec vue-tsc --noEmit`，Expected：全部通过，没有类型错误

- [ ] **Step 5: 提交**

```bash
git add frontend/package.json frontend/pnpm-lock.yaml frontend/src/api frontend/src/agent
git commit -m "feat(agent): 前端智能体接口、流解析与回答渲染"
```

---

### Task 9: 工作台页面重写

**Files:**
- Modify: `frontend/src/router.ts`（`/agent` 的 meta 改为 `{ title: '智能体工作台' }`，去掉 `filters: true`）、`frontend/src/views/agent/AgentView.vue`（重写）
- Create: `frontend/src/views/agent/AccessGate.vue`、`ConversationList.vue`、`AnswerCard.vue`、`TracePanel.vue`
- 不改：`frontend/src/mock/agent.ts`

**Interfaces:**
- Consumes：Task 8 的全部内容
- 组件契约：
  - `AccessGate`：无 props；emit `passed`。调用 `agentApi.login`，401 时显示 `访问码不正确`，429 时显示后端返回的 detail。
  - `ConversationList`：
    - props：`items: Conversation[]`、`activeId: string | null`、`hasMore: boolean`、`status: { ok: boolean; text: string }`
    - emit：`new`、`open(id)`、`more`
  - `AnswerCard`：
    - props：`turn: UiTurn`、`selected: boolean`
    - emit：`select`、`feedback(rating: 'like' | 'dislike' | null, content?: string)`、`copy`、`retry`
  - `TracePanel`：props 为 `turn: UiTurn | null`。总耗时在运行中时用 `Date.now() - startedAt` 每秒刷新，结束后用 `trace.elapsed_s`。

- [ ] **Step 1: 组件实现**

**AgentView**
- 三栏布局沿用现有的 `.agent` 网格样式（232px、自适应、340px），删除 `.ctx` 条和「依据」区块。
- 页面状态：`gate`、`convs`、`hasMore`、`activeCid`、`turns`、`selectedKey`、`controller: AbortController | null`。
- 挂载时：
  1. 调 `authStatus`；需要访问码且未通过时只渲染 `AccessGate`。
  2. 否则并行加载 `parameters` 和 `conversations`。
  3. 保留 `?ask=` 自动发送的逻辑：从 URL 里移除 `ask` 后，调用 `send(ask)`。
- `send(q)`：
  1. 运行中直接返回；
  2. 用 `newTurn(q)` 新建一轮并加入 `turns`，选中它；
  3. 用 `for await` 消费 `streamChat`，每个事件交给 `applyChatEvent`；
  4. 收到 `meta` 时，若 `activeCid` 为空，就设为返回的 `conversation_id`；
  5. 收到 `end` 后刷新对话列表，并在 1.5 秒后再刷新一次，以便拿到 Dify 异步起的名字。
- 错误处理：
  - `ApiError` 401：回到访问码界面；
  - `AbortError`：静默；
  - 其他错误：把这一轮标为 failed，错误文字为 `e.message`。
- `stop()`：有 `taskId` 时调用 `agentApi.stop`，等 `end`（状态 stopped）到来；没有 `taskId` 时直接 `abort()`，把这一轮标为 stopped。
- `openConv(id)` 和 `newChat()`：先 `controller?.abort()`（后台运行会继续），再加载或清空；打开对话时选中最后一轮。
- 运行中，输入框旁的按钮变成「停止」，发送按钮禁用。

**ConversationList**
- 时间格式：当天显示 `HH:mm`，否则显示 `MM-DD`。
- 底部状态：已连接时显示 `Dify Chatflow · 已连接`，失败时显示错误原因，用 `--alert` 色的圆点。

**AnswerCard**
- 结构：问题气泡（沿用现有的 `.u` 样式），下面是回答区。
- 回答区：用 `v-html="renderAnswer(turn.answer, turn.files)"` 渲染；样式用 `:deep(.tbl)` 复刻 `RichBlocks` 的表格样式，`:deep(img)` 设 `max-width: 100%`，`:deep(.file-card)` 用 1px `--line` 描边、圆角 8px。
- 运行中：显示「正在分析」和 `turn.progress`。
- 结束后：
  - status 为 `stopped` 时，在末尾显示灰字「已停止生成」；
  - status 为 `failed` 时，显示红字 `turn.error` 和「重试」按钮。
- 底部按钮：
  - 「有用」：再点一次取消；
  - 「需改进」：点击后展开一个单行输入框和「提交」按钮，可以不填直接提交；
  - 「复制」：调用 `copyText(answerPlainText(answer))`，结果用 `ElMessage` 提示；
  - **不要有**「存为报告」按钮。
- 被选中的一轮回答，左侧显示 2px `--ink` 竖线。

**TracePanel**
- 标题「执行过程」，右侧显示总耗时和 tokens（格式如 `11.6 s · 3,461 tokens`）。
- 节点列表复用现有 `.rail` 的视觉，但序号改成状态图标：运行中为红圈，成功为实心墨点，失败为红叉，已停止为灰色方块。
- 每行显示：标题、`typeLabel` 生成的灰色小标签、耗时（保留 1 位小数，单位 s）；有 `progress` 时在下一行显示。
- 点击节点展开 `outputs`：每个字段显示一个 `<pre>`，内容为 `formatOutput` 的结果，最大高度 220px、可滚动。`llm` 节点默认展开 `text` 字段。
- 没有执行过程（`turn` 为空或 `trace` 为空）时：
  - 有 turn 但没有 trace：显示「这条回答不是通过本系统生成的，没有执行过程记录」；
  - 完全没有 turn：显示「提问后这里会显示 Dify 的执行过程」。

**空状态**：标题「想了解什么？」，下面显示 Dify 的开场白和示例问题按钮，沿用现有 `.quick` 样式。

- [ ] **Step 2: 类型检查与单测**

Run: `cd frontend && pnpm exec vue-tsc --noEmit && pnpm test`，Expected：通过

- [ ] **Step 3: 在真实界面上确认**

后端（Dify 配置来自 `.env`）运行在 8010，前端用 `API_TARGET=http://127.0.0.1:8010 pnpm dev`。在 `/tmp/yq-shot/` 下写一个 Playwright 脚本（沿用之前截图脚本的写法），依次执行：
1. 打开 `/agent`，截图；确认顶部没有筛选栏，能看到示例问题。
2. 点第一个示例问题，等 `.file-card` 出现（最多 60 秒），截图；确认右栏至少有 10 个节点且都是成功状态，中栏有表格、图片和文件卡片。
3. 刷新页面，点左栏第一条对话，确认消息和执行过程都在。

逐张查看截图。控制台错误数必须为 0。

- [ ] **Step 4: 提交**

```bash
git add frontend/src/router.ts frontend/src/views/agent
git commit -m "feat(agent): 智能体工作台接入真实 Dify Chatflow"
```

---

### Task 10: 文档与完整验收

**Files:**
- Modify: `README.md`

- [ ] **Step 1: 更新 README**

- 页面表格中，「智能体工作台」一行的数据列改为「真实 Dify Chatflow（经后端 `/api/agent/*` 中转）」。
- 新增「智能体工作台（Dify）」小节，内容包括：
  - 6 个 `DIFY_*` 和 `AGENT_*` 配置项的说明（只写含义，不写实际值）；
  - `backend/agent.db` 的用途；
  - 外网部署要求：必须走 HTTPS；反向代理对 `/api/agent/chat` 设 `proxy_buffering off`，读超时不少于 300 秒；必须设置 `AGENT_ACCESS_CODE` 和 `AGENT_SESSION_SECRET`；限流按 `X-Forwarded-For` 最右侧一段计数，所以后端前面必须有反向代理。
- 「首次启动」里的 Python 路径补一句：「没有该路径时可用 `uv venv --python 3.12 .venv`」。

- [ ] **Step 2: 按设计 §5.7 完整手动验收**（真实 Dify）

逐项执行，并记录结果：
1. 提问后，右栏节点逐个亮起。
2. 回答中有表格、趋势图和 Word 卡片；下载 Word 后，用 `file` 命令检查应显示 `Microsoft Word 2007+`。
3. 等 5 分钟以上，再下载同一份 Word，仍然成功。
4. 刷新页面，从左栏打开这次对话，能看到消息和执行过程。
5. 追问「那湖南呢」，回答能接上上一轮。
6. 停止：运行到一半时点「停止」，回答显示「已停止生成」，右栏的运行中节点变为已停止。
7. 「需改进」加一句意见提交后，Dify 历史消息接口返回的 `feedback.rating` 为 `dislike`。
8. 以 `AGENT_ACCESS_CODE=测试码` 重启后端：页面出现访问码输入框；输错一次提示「访问码不正确」；输对后正常使用。验收结束后去掉这个配置，恢复无访问码启动。

- [ ] **Step 3: 全量测试与提交前检查**

Run: `cd backend && .venv/bin/python -m pytest -q && cd ../frontend && pnpm test && pnpm exec vue-tsc --noEmit`，Expected：全部通过。再执行 Global Constraints 里的提交前检查，必须没有输出。

- [ ] **Step 4: 提交**

```bash
git add README.md && git commit -m "docs: 智能体工作台 Dify 配置与外网部署说明"
```
