# 智能体工作台接入真实 Dify Chatflow · 设计

日期：2026-12-11 · 范围：只改「智能体工作台」（`/agent`）及其后端接口；报告中心不动。

## 1. 目的

智能体工作台目前播放写死的演示剧本（`frontend/src/mock/agent.ts`）。这一页要给专家看，所以改为接入真实的 Dify Chatflow「流感声量分析与报告助手」：

- **左栏**：对话记录，内容来自 Dify 的真实对话历史。
- **中栏**：和 Chatflow 真实对话。
- **右栏**：显示 Dify 本次运行实际经过的每个节点，取代原来固定的五个阶段。

## 2. 目标、非目标、反目标

**目标**
1. 在工作台提问后，由真实 Chatflow 作答。回答里的正文、表格、趋势图和 Word 报告都能正常显示和下载。
2. 右栏按 Dify 实际执行顺序逐个显示节点，包括名称、类型、状态和耗时，点开能看到关键输出。
3. 左栏列出 Dify 里的历史对话。点开能看到完整消息，可以在原对话里继续追问，Dify 会保留上下文。
4. 历史回答的执行过程在任何电脑上打开都能看到，前提是这次运行是经本系统发起的。
5. Dify 密钥只保存在后端 `.env` 里，浏览器和仓库都拿不到。
6. 系统会放到外网地址上，由专家自己访问，所以智能体的所有接口都要有统一访问码，没有访问码的人不能提问、看历史或下载文件。

**非目标**
- 报告中心不做任何改动：7 份模拟报告、定时任务、专家复核、「立即生成报告」都保持原样。工作台生成的 Word 报告不进入报告中心。
- 不做模拟 Dify。顶部的「演示模式」开关对工作台不起作用，工作台始终走真实 Dify。
- 不做对话重命名，不按专家区分对话历史，不接 Dify 知识库。（对话删除原列在这里，2026-12-11 按用户要求加入，见 §5.6 左栏。）
- 不改其他页面。访问码只保护 `/api/agent/*`，其他页面的接口仍然对外公开。
- 不负责外网部署本身（服务器、域名、证书、反向代理配置），只保证系统能在反向代理和 HTTPS 后面正常工作（见 §5.5）。

**反目标**（即使功能正常，出现以下情况也算失败）
- 密钥出现在浏览器请求、前端打包产物或任何已提交的文件里。
- 专家看到点了没有实际效果的按钮。所以原来只弹提示的「存为报告」要删掉。
- Dify 出错时偷偷回退到演示剧本，把模拟回答当成真实回答展示。

## 3. 已核实的 Dify 行为

以下来自 2026-12-11 的实测，问题用的是「广东和湖北26年声量对比」。

- 应用类型是 `advanced-chat`（Chatflow）。**没有输入变量**（`user_input_form` 为空），地区和时间由流程自己从问题里识别。`/v1/parameters` 提供开场白 `opening_statement` 和 3 个示例问题 `suggested_questions`。引用资料 `retriever_resource` 未开启，回答后的追问建议也未开启。
- 流程有 17 个节点，线性执行，依次为：用户输入 → 当前日期 → 识别地区、年度/月度与追问（LLM）→ 准备受控查询参数 → 查询流感声量（HTTP）→ 校验查询结果与统计口径 → 记住地区和查询意图（变量赋值）→ 是否有可分析数据（条件）→ 生成总结与结论（LLM）→ 准备同源图表与报告 → 生成声量趋势图与Word报告（HTTP）→ 整理图表与报告下载入口 → 是否已生成图表和报告（条件）→ 下载声量图表（HTTP）→ 下载声量报告（HTTP）→ 整理文件交付状态 → 返回总结、图表、结论与报告（回复）。
  - 节点标题以后可能会被修改，界面只按收到的事件显示，**不能写死节点名单**。
  - 「准备受控查询参数」节点会输出 `progress`，内容是给人看的进度文字，例如「正在查询多个地区的声量并比较数据覆盖情况。」。
- **流式事件**依次为：`workflow_started` → 若干组 `node_started` / `node_finished` → `message` → `message_end` → `workflow_finished`。
  - 每个事件顶层都带 `conversation_id`、`message_id`、`task_id`、`workflow_run_id`。
  - `node_*` 事件的 `data` 里有 `id`（本次执行 ID）、`node_id`、`node_type`、`title`、`index`、`status`、`elapsed_time`、`outputs`、`inputs`。
  - LLM 节点的 `outputs.usage` 里有 token 数。
  - 整次运行约 11.6 秒，约 3.5k tokens。
- **回答不是逐字流出的**。快结束时才分 5 段一次性到达，内容是 Markdown：几段正文、一张 Markdown 表格、`![图名.png](签名链接)` 和 `[流感声量分析报告.docx](签名链接)`。
- **文件链接**的形式是 `{Dify 地址}/files/tools/{upload_file_id}.{ext}?timestamp=…&nonce=…&sign=…`，带签名，会过期（Dify 默认约 5 分钟）。
  - `message_end` 和 `workflow_finished` 的 `files` 里每个文件有 `related_id`（就是 `upload_file_id`）、`filename`、`extension`、`mime_type`、`size`、`type`、`url`。所以流式阶段就能显示下载卡片的文件名和大小。
  - 实测中，每个链接都完整地出现在同一个 `message` 分块里，没有被拆开。
- **停止**：调用停止接口后，Dify 不再为正在运行的节点发 `node_finished`，也不发 `message_end`，只发一个 `workflow_finished`，其中 `status` 为 `"stopped"`、`error` 为 `"Aborted: User requested stop"`，流随后结束。
- **失败**：未实测。按 Dify 文档，失败时可能出现两种情况：一是 `error` 事件，带 `status`、`code`、`message`；二是 `workflow_finished` 的 `status` 为 `"failed"` 并带 `error`。两种都要处理。
- **敏感信息**：HTTP 节点的 `node_finished` 带有 `process_data.request`，即原始请求报文，里面有调用内部查询服务时用的明文 `X-API-Key`。节点的 `inputs` 也可能带请求内容。**这两个字段一律不转发、不存储。**
- `GET /v1/messages?conversation_id=&user=` 每次调用都会**重新签发**文件链接。返回的 `message_files` 里每个文件有 `upload_file_id`、`filename`、`type`、`mime_type`、`size`、`url`，每条消息还有 `feedback`。这个接口**不返回节点明细**。`/v1/workflows/run/{id}` 只有整次运行的汇总，也没有节点明细。
- `GET /v1/conversations?user=` 按 `user` 标识隔离，返回 `id`、`name`（Dify 自动起的名字）、`updated_at`，用 `last_id` 翻页，有 `has_more`。
- 其他会用到的接口：停止 `POST /v1/chat-messages/{task_id}/stop`，反馈 `POST /v1/messages/{message_id}/feedbacks`，参数是 `rating`（`like`、`dislike` 或 `null`）、`user`、`content`。

## 4. 方案

| 方案 | 做法 | 结论 |
|---|---|---|
| **A. 后端中转（选定）** | FastAPI 新增 `/api/agent/*` 接口，由后端带着密钥调用 Dify，把事件整理后转发给前端；执行过程存在后端；文件下载也经过后端 | 用户选定。密钥只在后端；任何电脑打开历史都能看到执行过程；打包部署后照样能用；接口和总设计文档 §6 一致，可作为正式系统的参考 |
| B. 前端开发服务器转发 | Vite 代理在转发时带上密钥，后端不改 | 未选。只在 `pnpm dev` 下可用；执行过程只能存在各自浏览器里，换电脑就看不到 |
| C. 浏览器直连 Dify | 密钥放在前端 | 排除。密钥会暴露，违反总设计文档「浏览器端不出现任何 Dify 密钥」的要求 |

## 5. 设计

### 5.1 配置

在仓库根目录的 `.env` 里新增以下配置；`.env.example` 也加上对应的空项：

| 变量 | 说明 | 默认值 |
|---|---|---|
| `DIFY_BASE_URL` | Dify 接口地址，带 `/v1` | 空 |
| `DIFY_API_KEY` | Chatflow 应用密钥 | 空 |
| `DIFY_USER` | 本系统在 Dify 里使用的统一用户标识，所有专家共用同一份对话历史（当前登录是模拟的） | `yuqing-platform` |
| `AGENT_DB_PATH` | 执行过程存储文件 | `backend/agent.db` |
| `AGENT_ACCESS_CODE` | 统一访问码。留空表示不设访问码，只适合本机开发 | 空 |
| `AGENT_SESSION_SECRET` | 访问凭证的签名密钥。留空时每次启动随机生成，重启后专家需要重新输入访问码 | 空 |

- `DIFY_BASE_URL` 或 `DIFY_API_KEY` 没填时，所有 `/api/agent/*` 接口返回 503，提示「未配置 Dify」。
- `backend/agent.db*` 要写进 `.gitignore`。
- Dify 的实际地址和密钥**不得写入任何会提交的文件**，包括本设计文档、测试夹具和 README。

### 5.2 后端（`backend/app/dify/` 与 `backend/app/api/agent.py`）

**Dify 客户端**：用 httpx 调用 Dify，统一带上 `Authorization` 和 `user`。普通请求的超时按秒计；流式请求的读超时不少于 300 秒。

**接口**

| 接口 | 说明 |
|---|---|
| `GET /api/agent/parameters` | 返回开场白和示例问题，缓存约 10 分钟 |
| `GET /api/agent/conversations?last_id=&limit=` | 对话列表，返回 `id`、`name`、`updated_at` 和 `has_more`，按 `updated_at` 倒序 |
| `DELETE /api/agent/conversations/{cid}` | 删除对话：转发给 Dify `DELETE /v1/conversations/{cid}`（Dify 返回 404 视为已删除），再删掉本地这个对话的执行过程记录 |
| `GET /api/agent/conversations/{cid}/messages` | 这个对话最近的消息，最多 100 条，按时间正序。每条包括：`id`、`query`、`answer`（文件链接已改写，见下文）、`files[]`、`feedback`、`created_at`，以及 `trace`（本地有记录时附上，否则为 `null`） |
| `POST /api/agent/chat` | 请求体是 `{query, conversation_id?}`，返回 `text/event-stream`，事件格式见下文 |
| `POST /api/agent/stop` | 请求体是 `{task_id}`，转发给 Dify 的停止接口 |
| `POST /api/agent/messages/{mid}/feedback` | 请求体是 `{rating, content?}`，转发给 Dify |
| `GET /api/agent/files/{cid}/{mid}/{file_id}` | 下载文件，处理方式见下文 |

`files[]` 中每个文件的字段：`id`（即 `upload_file_id`）、`filename`、`type`（`image` 或 `document`）、`mime_type`、`size`、`url`（指向本系统的下载地址）。

**文件下载**的处理方式：
1. 调用 Dify `/v1/messages` 拿到这条消息的最新签名链接。
2. 由后端取回文件，原样转给浏览器，并带上正确的 `Content-Type` 和中文文件名（`Content-Disposition: attachment; filename*=UTF-8''…`；图片用 inline）。
3. 消息不在最近 100 条里时，用 `first_id` 继续往前翻页查找。
4. 找不到返回 404。

**链接改写**：回答正文里所有 `{Dify 地址的协议+主机+端口}/files/tools/{uuid}.{ext}?…` 都改写成 `/api/agent/files/{cid}/{mid}/{uuid}`。流式回答和历史消息都要改写。

**`/api/agent/chat` 的 SSE 事件**（每条格式为 `event: <名称>\ndata: <JSON>`）：

| 事件 | 字段 | 来源 |
|---|---|---|
| `meta` | `conversation_id`、`message_id`、`task_id`、`workflow_run_id` | 第一个带这些字段的 Dify 事件 |
| `node` | `id`（执行 ID）、`node_id`、`title`、`node_type`、`index`、`status`（`running` / `succeeded` / `failed` / `stopped`）、`elapsed_s`、`progress?`、`tokens?`、`outputs`、`error?` | `node_started` 发一次，状态为 `running`；`node_finished` 再发一次，状态为最终状态。前端按 `id` 合并 |
| `answer` | `text` | 对应 `message`，前端追加到回答末尾 |
| `answer_replace` | `text` | 对应 `message_replace`，前端整段替换 |
| `end` | `status`（`succeeded` / `stopped` / `failed`）、`conversation_id`、`message_id`、`answer`（改写后的完整回答）、`files[]`、`total_tokens`、`elapsed_s`、`error?` | 以 `workflow_finished` 为准，`message_end` 提供文件和用量。停止时没有 `message_end`，`files` 为空 |
| `error` | `message` | Dify 的 `error` 事件、连接失败或超时 |

- **节点只转发 `outputs`**，`inputs`、`process_data` 和 `execution_metadata` 一律丢弃。`outputs` 在转发和存储前依次处理：
  1. 做与回答正文相同的文件链接改写。
  2. 脱敏：任何字段名含 `key`、`token`（`tokens` 和 `usage` 除外）、`secret`、`password`、`authorization` 的值，以及形如 `X-API-Key: …`、`Authorization: …` 的请求头行，都替换成 `***`。
  3. 每个字段值转成字符串，最多 4000 字符，超出部分截断并标明「已截断」。
- `end.answer` 是整段回答的最终文本。前端收到后用它替换流式拼接的结果，这样即使某个链接被拆在两个分块里，最终显示也是对的。
- 收到 `stopped` 或 `failed` 结束时，还处于 `running` 的节点标为相应状态，再推送一次 `node` 事件。
- `ping` 等其他事件忽略，不能因为收到不认识的事件而中断。

**断线处理**：浏览器断开时（例如切换了对话、关闭了页面），后端停止向前端转发，但继续读完 Dify 的流，把执行过程存完整。

### 5.3 访问控制

**用 Cookie 而不用请求头**：趋势图是用 `<img>` 加载的，Word 是点链接下载的，这两种请求都没法自己加请求头，只有 Cookie 会被浏览器自动带上。

**流程**
1. `AGENT_ACCESS_CODE` 不为空时，除登录、登出和状态查询这三个接口外，所有 `/api/agent/*` 都要校验访问凭证 Cookie，校验不通过返回 401。
2. `POST /api/agent/auth` 的请求体是 `{code}`。比对时用常数时间比较。比对正确就下发 Cookie，有效期 30 天。
   - Cookie 内容是带过期时间、用 `AGENT_SESSION_SECRET` 做 HMAC 签名的凭证。
   - 属性为 `HttpOnly`、`SameSite=Lax`、`Path=/api/agent`。请求经 HTTPS 到达时（含反向代理传来的 `X-Forwarded-Proto: https`）加上 `Secure`。
3. 防暴力尝试：同一 IP 在 10 分钟内输错 5 次，锁定 10 分钟。计数存在内存里即可，取 IP 时考虑 `X-Forwarded-For`。
4. `POST /api/agent/logout` 清除 Cookie。
5. `GET /api/agent/auth` 返回是否需要访问码、当前是否已通过，供前端判断。

**前端**
- 打开工作台时，如果需要访问码且还没通过，三栏都不加载，页面中间显示「请输入访问码」的输入框。
- 输入正确后正常加载。
- 之后任何接口返回 401（比如凭证过期），都回到这个输入框。

### 5.4 执行过程存储

用单独的 SQLite 文件 `AGENT_DB_PATH`，不放进 `local.db`。原因是 README 要求修改字典后删掉 `local.db` 重新同步，放在一起会把执行过程一并删掉。

表 `agent_trace` 的字段：`message_id`（主键）、`conversation_id`、`workflow_run_id`、`query`、`status`、`elapsed_s`、`total_tokens`、`nodes_json`（按开始顺序排列的节点数组，格式同 `node` 事件的最终状态）、`created_at`。

运行结束、失败或被停止时都要写入记录；已有的记录直接覆盖。

### 5.5 外网部署相关

- SSE 响应带上 `Cache-Control: no-cache` 和 `X-Accel-Buffering: no`，避免 Nginx 一类的反向代理把流式内容攒着不发。
- README 里写明对外部署的要求：
  - 必须走 HTTPS，否则访问码和 Cookie 会以明文传输；
  - 反向代理要关闭对 `/api/agent/chat` 的缓冲，并把读超时设到 300 秒以上；
  - 必须设置 `AGENT_ACCESS_CODE` 和 `AGENT_SESSION_SECRET`。
- 「复制」按钮优先用剪贴板接口。剪贴板接口在非 HTTPS 页面上不可用，这时退回到选中文本后复制的旧方法，不能静默失败。

### 5.6 前端

**路由与依赖**
- `/agent` 路由的 `meta.filters` 改为 `false`，页面顶部的筛选栏不再显示。原来中栏顶部的「本次对话的分析范围」条也删掉。
- 页面布局保持三栏，视觉风格沿用现有页面。
- `AgentView.vue` 不再引用 `mock/agent.ts`，但**这个文件要保留**：报告中心的 `ReportsView.vue` 引用了其中的 `STAGES`，`mock/reports.ts` 引用了其中的 `SCENARIOS`。

**左栏**
- 顶部是「新建对话」按钮。
- 下面是对话列表：显示 Dify 起的名字，名字为空时用第一条问题代替；显示更新时间，当天只显示时分，否则显示月日。还有更多时显示「加载更多」。
- 一次运行结束后刷新列表，因为 Dify 起名字是异步的。
- 每条对话可以删除：鼠标移上去出现「删除」，点击后在这一行里确认（提示删除后所有人都看不到且无法恢复），确认后调用 Dify 删除对话，并删掉本地的执行过程记录。所有拿到访问码的人都能删，删除对所有人生效。正在运行的对话不能删；删的是正在看的对话时，中栏回到新对话。
- 底部显示连接状态：「Dify Chatflow · 已连接」，或者显示错误原因。

**中栏**
- 空白时显示 Dify 开场白和示例问题，点击示例问题直接发送。
- 回答用 markdown-it 渲染，关闭 HTML（`html: false`）。表格沿用现有表格样式。
- 图片内嵌显示，宽度不超过正文宽度，点击在新标签页打开原图。
- 指向 `document` 类型文件的链接渲染成下载卡片，显示文件名和大小，点击即下载。
- 运行中，回答气泡显示「正在分析」，有 `progress` 文字时一并显示。此时输入框旁的按钮变成「停止」，点击调用停止接口；停止后在回答末尾标注「已停止生成」。
- 每条回答底部：
  - 「有用」和「需改进」两个按钮。再点一次取消。点「需改进」时可以选填一句意见，一并提交。状态从 Dify 的 `feedback` 回显。
  - 「复制」按钮，复制正文。图片和文件那几行去掉，表格保留 Markdown 格式。
  - **删除「存为报告」按钮。**
- 运行失败时，在回答气泡里显示错误原因和「重试」按钮。重试就是用同一个问题在同一个对话里重新发送。

**右栏「执行过程」**
- 标题行显示总耗时和总 tokens。
- 节点按开始顺序列出，每行包括：状态图标（运行中、成功、失败、已停止）、节点标题、类型标签、耗时，有 `progress` 的在下面显示。
- 类型标签对照：`llm` 显示为大模型，`code` 为代码，`http-request` 为接口，`if-else` 为条件，`assigner` / `variable-assigner` 为变量，`answer` 为回复，`start` 为开始，`knowledge-retrieval` 为知识检索，其他类型直接显示原值。
- 点击节点展开输出：能解析成 JSON 的就格式化显示，否则显示原文。LLM 节点默认展开它写的文字。
- 默认显示最新一条回答的执行过程。点击中栏较早的回答，右栏切换到那条回答的过程，并高亮被选中的回答。没有过程记录的回答显示「这条回答不是通过本系统生成的，没有执行过程记录」。
- 原来的「依据」区块删除，因为这个应用没有开启引用资料。

**其他行为**
- 运行中可以切换对话或新建对话。前端中止当前请求，后台运行照常完成，完成后能在历史里看到。
- 「真伪与线索」页通过 `/agent?ask=…` 跳过来时自动发送问题，这个行为保留。
- **已知局限**：这个流程只回答流感声量。从真伪页带过来的其他病原问题，回答内容以 Dify 的实际输出为准，本系统不做额外处理。

### 5.7 测试

**后端（pytest，不连真实 Dify）**
- 设计阶段已录好两段真实事件流：一次正常运行，一次中途停止。原始文件不入库，由实现者整理后放入 `backend/tests/fixtures/`，整理方式：
  - 删除所有节点的 `inputs`、`process_data`；
  - 所有主机（Dify 地址、报告服务的公网和内网地址）改成 `dify.example` 或 `svc.example`；
  - 签名参数换成假值；
  - 夹具中不得出现任何密钥（入库前用 `grep -i 'x-api-key\|app-'` 自查）。
- 失败情况按 §3 的两种形态手写夹具。
- 覆盖：事件整理（含 `outputs` 截断、脱敏和未知事件）、停止时把运行中的节点标为已停止、文件链接改写、执行过程的写入和读取、各接口的正常和异常情况（用 httpx `MockTransport` 模拟 Dify）、未配置 Dify 时返回 503、浏览器断开后仍然存完执行过程。

**前端（vitest）**
- SSE 流解析（包括一条事件被拆成两个分块的情况）。
- 节点事件合并。
- Markdown 中的文件链接渲染成下载卡片、图片链接正确显示。

**手动验收**：对真实 Dify 走一遍完整流程：
1. 提问，右栏逐个节点亮起。
2. 回答出现表格、趋势图和 Word 卡片，Word 可以下载并打开。
3. 隔 5 分钟以上再下载，仍然成功。
4. 刷新页面后从左栏打开这次对话，能看到消息和执行过程。
5. 追问「那湖南呢」，回答能接上上一轮。
6. 停止和反馈功能正常。

### 5.8 文档

README 的页面表格里，智能体工作台一行改为「真实 Dify Chatflow」，并补充 `DIFY_*` 配置说明（不写实际地址和密钥）。

## 6. 留给实现者决定

- 缓存时长、分页的具体交互方式、样式细节。
- 事件字段在上文语义范围内的具体命名。
- markdown-it 是否需要插件。
- 后端模块的内部拆分方式。
