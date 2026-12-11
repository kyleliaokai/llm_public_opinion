<script setup lang="ts">
import { ElMessage } from 'element-plus'
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { agentApi, streamChat, type Conversation } from '@/api/agent'
import { ApiError } from '@/api/client'
import { copyText } from '@/agent/clipboard'
import { errorText } from '@/agent/errors'
import { answerPlainText, renderAnswer } from '@/agent/markdown'
import { applyChatEvent, newTurn, turnFromMessage, type UiTurn } from '@/agent/reducer'
import AccessGate from './AccessGate.vue'
import AnswerCard from './AnswerCard.vue'
import ConversationList from './ConversationList.vue'
import TracePanel from './TracePanel.vue'

const route = useRoute()
const router = useRouter()

const gate = ref<'checking' | 'locked' | 'open'>('checking')
const convs = ref<Conversation[]>([])
const hasMore = ref(false)
const activeCid = ref<string | null>(null)
const turns = ref<UiTurn[]>([])
const selectedKey = ref<string | null>(null)
const controller = ref<AbortController | null>(null)

const status = ref({ ok: true, text: '正在连接 Dify…' })
const opening = ref('')
const suggested = ref<string[]>([])
const input = ref('')
const loadingMsgs = ref(false)
const loadingMore = ref(false)
const stopping = ref(false)
const deletingId = ref<string | null>(null)
const scroller = ref<HTMLDivElement>()

const running = computed(() => controller.value !== null)
const lockedId = computed(() => (running.value ? activeCid.value : null)) // 正在运行的对话不能删
const selectedTurn = computed(() => turns.value.find((t) => t.key === selectedKey.value) ?? turns.value.at(-1) ?? null)
const openingHtml = computed(() => renderAnswer(opening.value, []))

const isUnauthorized = (e: unknown) => e instanceof ApiError && e.status === 401
const isAbort = (e: unknown) => (e as { name?: string } | null)?.name === 'AbortError'

let timers: number[] = []
let openSeq = 0 // 打开对话时丢弃过期的消息请求
let stopPending = false // 还没拿到任务号时点了停止：等 meta 带来 task_id 再调停止接口

function lock() {
  gate.value = 'locked'
}

/** 把某一轮滚到可视区顶部，回答从开头读起。 */
function scrollToTurn(key: string) {
  nextTick(() => {
    const box = scroller.value
    const el = box?.querySelector<HTMLElement>(`[data-key="${key}"]`)
    if (box && el) box.scrollTo({ top: el.offsetTop - 20, behavior: 'smooth' })
  })
}

function nearBottom(): boolean {
  const box = scroller.value
  return !!box && box.scrollHeight - box.scrollTop - box.clientHeight < 80
}

async function refreshConvs() {
  try {
    const r = await agentApi.conversations()
    convs.value = r.data.items
    hasMore.value = r.data.has_more
    status.value = { ok: true, text: 'Dify Chatflow · 已连接' }
  } catch (e) {
    if (isUnauthorized(e)) lock()
    else status.value = { ok: false, text: errorText(e) }
  }
}

async function loadMore() {
  const last = convs.value.at(-1)
  if (!last || loadingMore.value) return
  loadingMore.value = true
  try {
    const r = await agentApi.conversations(last.id)
    const seen = new Set(convs.value.map((c) => c.id))
    convs.value = [...convs.value, ...r.data.items.filter((c) => !seen.has(c.id))]
    hasMore.value = r.data.has_more
  } catch (e) {
    if (isUnauthorized(e)) lock()
    else ElMessage.error(`加载对话失败：${errorText(e)}`)
  } finally {
    loadingMore.value = false
  }
}

/** 返回错误原因（没有错误时为 null），由调用方写入连接状态。 */
async function loadParameters(): Promise<string | null> {
  try {
    const d = (await agentApi.parameters()).data
    opening.value = typeof d.opening_statement === 'string' ? d.opening_statement : ''
    suggested.value = Array.isArray(d.suggested_questions)
      ? d.suggested_questions.filter((q): q is string => typeof q === 'string' && q.trim() !== '')
      : []
    return null
  } catch (e) {
    if (!isUnauthorized(e)) return errorText(e)
    lock()
    return null
  }
}

/** 通过访问码（或不需要访问码）后进入工作台。 */
async function enter() {
  gate.value = 'open'
  const ask = route.query.ask
  if (typeof ask === 'string' && ask.trim()) {
    const { ask: _drop, ...rest } = route.query
    void router.replace({ query: rest })
    void send(ask)
  }
  const [, paramsError] = await Promise.all([refreshConvs(), loadParameters()])
  if (paramsError) status.value = { ok: false, text: paramsError }
}

async function send(q?: string) {
  const text = (q ?? input.value).trim()
  if (!text || running.value || loadingMsgs.value) return
  if (q === undefined) input.value = ''
  stopping.value = false
  stopPending = false
  const turn = reactive(newTurn(text))
  turns.value.push(turn)
  selectedKey.value = turn.key
  scrollToTurn(turn.key)
  const ctrl = new AbortController()
  controller.value = ctrl
  let anchored = false
  try {
    for await (const ev of streamChat(text, activeCid.value, ctrl.signal)) {
      if (ctrl.signal.aborted) return
      applyChatEvent(turn, ev)
      if (ev.event === 'meta') {
        if (!activeCid.value) activeCid.value = ev.data.conversation_id
        if (stopPending) {
          stopPending = false
          void requestStop(turn, ev.data.task_id, ctrl)
        }
      }
      // 回答到达时，若用户没往上翻，把这一轮滚到顶部，从回答开头读起
      if (!anchored && (ev.event === 'answer' || ev.event === 'answer_replace' || ev.event === 'end')) {
        anchored = true
        if (nearBottom()) scrollToTurn(turn.key)
      }
      if (ev.event === 'end') {
        void refreshConvs()
        timers.push(window.setTimeout(refreshConvs, 1500)) // Dify 异步起名
      }
    }
    if (turn.status === 'running') {
      turn.status = 'failed'
      turn.progress = null
      turn.error = turn.error ?? '连接意外结束'
    }
  } catch (e) {
    if (isAbort(e)) return
    turn.status = 'failed'
    turn.progress = null
    if (isUnauthorized(e)) {
      turn.error = '访问凭证已失效，请重新输入访问码后重试'
      lock()
    } else {
      turn.error = errorText(e)
    }
  } finally {
    if (controller.value === ctrl) {
      controller.value = null
      stopPending = false // 没等到 meta 就结束或出错时，待停止随本轮一起作废
    }
  }
}

function stop() {
  const turn = turns.value.at(-1)
  if (!turn || !controller.value || stopping.value) return
  stopping.value = true // 按钮显示「正在停止…」并保持禁用到本轮结束
  if (turn.taskId) void requestStop(turn, turn.taskId)
  else stopPending = true
}

/**
 * 调停止接口，之后由流里的 end（status 为 stopped）收尾。
 * fallback 表示这是 meta 之前点的停止：接口失败时退回到中止请求并标为已停止。
 */
async function requestStop(turn: UiTurn, taskId: string, fallback?: AbortController) {
  try {
    await agentApi.stop(taskId)
  } catch (e) {
    if (isUnauthorized(e)) lock()
    else ElMessage.error(`停止失败：${errorText(e)}`)
    if (fallback && controller.value === fallback) {
      fallback.abort()
      controller.value = null
      turn.status = 'stopped'
      turn.progress = null
    } else {
      stopping.value = false
    }
  }
}

/** 中止当前请求；后台运行照常完成，之后能在历史里看到。 */
function detach() {
  if (!controller.value) return
  controller.value.abort()
  controller.value = null
  void refreshConvs()
}

async function openConv(id: string) {
  if (id === activeCid.value) return
  detach()
  const seq = ++openSeq
  activeCid.value = id
  turns.value = []
  selectedKey.value = null
  loadingMsgs.value = true
  try {
    const r = await agentApi.messages(id)
    if (seq !== openSeq) return
    turns.value = r.data.items.map(turnFromMessage)
    const last = turns.value.at(-1)
    selectedKey.value = last?.key ?? null
    if (last) scrollToTurn(last.key)
  } catch (e) {
    if (seq !== openSeq) return
    // 没加载出来就不算打开：不高亮、再点会重试，追问也不会发进看不见的对话。
    // 401 同样清掉，重新输入访问码后回到新对话，由专家再点一次。
    activeCid.value = null
    if (isUnauthorized(e)) lock()
    else ElMessage.error(`打开对话失败：${errorText(e)}`)
  } finally {
    if (seq === openSeq) loadingMsgs.value = false
  }
}

/** 删除对话（Dify 里所有人共用的那份）；删的是正在看的对话时回到新对话。 */
async function removeConv(id: string) {
  if (deletingId.value || id === lockedId.value) return
  deletingId.value = id
  try {
    await agentApi.deleteConversation(id)
    convs.value = convs.value.filter((c) => c.id !== id)
    if (activeCid.value === id) newChat()
    ElMessage.success('已删除对话')
  } catch (e) {
    if (isUnauthorized(e)) lock()
    else ElMessage.error(`删除失败：${errorText(e)}`)
  } finally {
    deletingId.value = null
  }
}

function newChat() {
  detach()
  openSeq++
  loadingMsgs.value = false
  activeCid.value = null
  turns.value = []
  selectedKey.value = null
}

async function feedback(t: UiTurn, rating: 'like' | 'dislike' | null, content?: string) {
  if (!t.id) return
  const prev = t.feedback
  t.feedback = rating
  try {
    await agentApi.feedback(t.id, rating, content)
    if (rating) ElMessage.success(rating === 'like' ? '已记录：有用' : '已记录：需改进')
  } catch (e) {
    t.feedback = prev
    if (isUnauthorized(e)) lock()
    else ElMessage.error(`反馈失败：${errorText(e)}`)
  }
}

async function copy(t: UiTurn) {
  if (await copyText(answerPlainText(t.answer))) ElMessage.success('已复制')
  else ElMessage.error('复制失败，请手动选中文字复制')
}

function onEnter(e: KeyboardEvent) {
  if (e.isComposing || e.keyCode === 229) return // 输入法选字时的回车不发送
  e.preventDefault()
  void send()
}

onMounted(async () => {
  try {
    const s = (await agentApi.authStatus()).data
    if (s.required && !s.ok) {
      lock()
      return
    }
  } catch (e) {
    status.value = { ok: false, text: errorText(e) }
  }
  await enter()
})

onBeforeUnmount(() => {
  timers.forEach(clearTimeout)
  timers = []
  controller.value?.abort()
})
</script>

<template>
  <div v-if="gate === 'checking'" class="agent-blank"></div>
  <div v-else-if="gate === 'locked'" class="agent-blank gate-wrap"><AccessGate @passed="enter" /></div>
  <div v-else class="agent">
    <ConversationList
      :items="convs" :active-id="activeCid" :has-more="hasMore" :status="status"
      :locked-id="lockedId" :deleting-id="deletingId"
      @new="newChat" @open="openConv" @more="loadMore" @remove="removeConv"
    />

    <section class="chat">
      <div ref="scroller" class="msgs">
        <p v-if="loadingMsgs" class="loading">正在加载对话…</p>
        <div v-else-if="!turns.length" class="empty">
          <h2>想了解什么？</h2>
          <!-- renderAnswer 关闭了 HTML，输出可安全用于 v-html -->
          <div v-if="opening" class="opening" v-html="openingHtml"></div>
          <div v-if="suggested.length" class="quick">
            <button v-for="q in suggested" :key="q" @click="send(q)">{{ q }}</button>
          </div>
        </div>
        <AnswerCard
          v-for="t in turns" :key="t.key" :turn="t" :selected="t.key === selectedTurn?.key"
          @select="selectedKey = t.key"
          @feedback="(rating, content) => feedback(t, rating, content)"
          @copy="copy(t)"
          @retry="send(t.query)"
        />
      </div>

      <div class="composer">
        <textarea
          v-model="input" rows="2" maxlength="2000" placeholder="输入问题，Enter 发送，Shift + Enter 换行"
          @keydown.enter.exact="onEnter"
        ></textarea>
        <button v-if="running" class="send stop" :disabled="stopping" @click="stop">{{ stopping ? '正在停止…' : '停止' }}</button>
        <button class="send" :disabled="running || loadingMsgs || !input.trim()" @click="send()">发送</button>
      </div>
    </section>

    <TracePanel :turn="selectedTurn" />
  </div>
</template>

<style scoped>
.agent, .agent-blank { height: calc(100vh - 57px); min-height: 640px; min-width: 1280px; }
.agent { display: grid; grid-template-columns: 232px minmax(0, 1fr) 340px; }
.gate-wrap { display: flex; align-items: center; justify-content: center; padding-bottom: 80px; }

.chat { display: flex; flex-direction: column; min-height: 0; }
.msgs { position: relative; flex: 1; overflow-y: auto; padding: 20px 40px; display: flex; flex-direction: column; gap: 18px; }
.loading { margin: auto; color: var(--ink-3); font-size: 12.5px; }
.empty { margin: auto; max-width: 560px; text-align: center; }
.empty h2 { font-size: 22px; font-weight: 600; margin: 0 0 6px; }
.opening { color: var(--ink-2); margin: 0 0 18px; line-height: 1.7; }
.opening :deep(p) { margin: 4px 0; }
.quick { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }
.quick button { text-align: left; border: 1px solid var(--line); background: var(--bg); border-radius: 8px; padding: 10px 12px; font-size: 13px; cursor: pointer; color: var(--ink); }
.quick button:hover { border-color: var(--ink); }
.composer { border-top: 1px solid var(--line); padding: 12px 20px 16px; display: flex; gap: 10px; align-items: flex-end; }
.composer textarea { flex: 1; resize: none; border: 1px solid var(--line); border-radius: 8px; padding: 9px 12px; font: inherit; font-size: 13.5px; outline: none; }
.composer textarea:focus { border-color: var(--ink); }
.send { height: 38px; padding: 0 18px; border-radius: 8px; border: 1px solid var(--ink); background: var(--ink); color: var(--bg); cursor: pointer; }
.send:disabled { opacity: .35; cursor: not-allowed; }
.send.stop { background: var(--bg); color: var(--ink); }
</style>
