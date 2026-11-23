<script setup lang="ts">
import { ElMessage } from 'element-plus'
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import RichBlocks, { type Block } from '@/components/common/RichBlocks.vue'
import SourceBadge from '@/components/common/SourceBadge.vue'
import { HISTORY, pickScenario, QUICK, STAGES, type Citation, type StepLog } from '@/mock/agent'
import { useFiltersStore } from '@/stores/filters'
import { useMetaStore } from '@/stores/meta'

const route = useRoute()
const router = useRouter()
const filters = useFiltersStore()
const meta = useMetaStore()

interface Msg { role: 'user' | 'assistant'; text?: string; blocks?: Block[]; done?: boolean; feedback?: 'up' | 'down' | null; title?: string }
const messages = ref<Msg[]>([])
const input = ref('')
const running = ref(false)
const stageState = ref<('idle' | 'run' | 'done')[]>(STAGES.map(() => 'idle'))
const logs = ref<(StepLog & { at: number })[]>([])
const citations = ref<Citation[]>([])
const activeConv = ref<string | null>(null)
const scroller = ref<HTMLDivElement>()
let timers: number[] = []
let t0 = 0

const ctx = computed(() => {
  const p = filters.pathogens.map((c) => meta.pathogenByCode(c)?.name_zh ?? c)
  const country = filters.country ? meta.countryByIso(filters.country)?.name_zh ?? filters.country : '全球'
  const prov = filters.province ? meta.provinceByCode(filters.province)?.name_zh : null
  return [
    { k: '病原', v: p.length ? p.join('、') : '全部' },
    { k: '地区', v: prov ? `${country} / ${prov}` : country },
    { k: '时间', v: `${filters.start} 至 ${filters.end}` },
  ]
})

function later(ms: number, fn: () => void) { timers.push(window.setTimeout(fn, ms)) }
function scrollDown() { nextTick(() => scroller.value?.scrollTo({ top: scroller.value.scrollHeight, behavior: 'smooth' })) }

function send(q?: string) {
  const text = (q ?? input.value).trim()
  if (!text || running.value) return
  input.value = ''
  const sc = pickScenario(text)
  messages.value.push({ role: 'user', text })
  const reply: Msg = { role: 'assistant', blocks: [], done: false, feedback: null, title: sc.title }
  messages.value.push(reply)
  const live = messages.value[messages.value.length - 1]
  running.value = true
  stageState.value = STAGES.map(() => 'idle')
  logs.value = []
  citations.value = []
  t0 = performance.now()
  scrollDown()

  // node_started / node_finished
  let t = 300
  sc.steps.forEach((s, i) => {
    later(t, () => {
      stageState.value = stageState.value.map((st, k) => (k < s.stage ? 'done' : k === s.stage ? 'run' : st))
      logs.value.push({ ...s, at: Math.round(performance.now() - t0) })
      if (i === sc.steps.length - 1) citations.value = sc.citations
    })
    t += s.ms
  })
  // message stream: reveal blocks one by one, paragraphs character by character
  sc.blocks.forEach((b) => {
    if (b.type === 'p') {
      const full = b.text
      const cur: Block = { type: 'p', text: '', muted: b.muted }
      later(t, () => { live.blocks!.push(cur); scrollDown() })
      for (let c = 4; c <= full.length + 3; c += 4) {
        const n = c
        later(t + (n / 4) * 28, () => { (cur as any).text = full.slice(0, n) })
      }
      t += (full.length / 4) * 28 + 120
    } else {
      later(t, () => { live.blocks!.push(b); scrollDown() })
      t += b.type === 'chart' ? 500 : 260
    }
  })
  later(t + 100, () => {
    stageState.value = STAGES.map(() => 'done')
    live.done = true
    running.value = false
    scrollDown()
  })
}

function stop() {
  timers.forEach(clearTimeout)
  timers = []
  running.value = false
  const last = messages.value.at(-1)
  if (last?.role === 'assistant') { last.done = true; last.blocks!.push({ type: 'p', muted: true, text: '已停止生成。' }) }
  stageState.value = stageState.value.map((s) => (s === 'run' ? 'idle' : s))
}

function newChat() {
  stop()
  messages.value = []
  logs.value = []
  citations.value = []
  stageState.value = STAGES.map(() => 'idle')
  activeConv.value = null
}

function openConv(id: string, title: string) {
  newChat()
  activeConv.value = id
  send(title)
}

function feedback(m: Msg, v: 'up' | 'down') {
  m.feedback = m.feedback === v ? null : v
  if (m.feedback) ElMessage.success(v === 'up' ? '已记录：有用' : '已记录：需改进，将回传给模型团队')
}

function toReport(m: Msg) {
  ElMessage.success(`已存入报告中心：${m.title}`)
  router.push({ path: '/reports', query: route.query })
}

const elapsed = computed(() => (logs.value.length ? (logs.value.at(-1)!.at / 1000).toFixed(1) : '0.0'))

onMounted(() => {
  const ask = route.query.ask
  if (typeof ask === 'string' && ask) {
    const { ask: _drop, ...rest } = route.query
    router.replace({ query: rest })
    later(200, () => send(ask))
  }
})
onBeforeUnmount(() => timers.forEach(clearTimeout))
</script>

<template>
  <div class="agent">
    <aside class="convs">
      <button class="new" @click="newChat">新建对话</button>
      <h4>最近对话</h4>
      <ul>
        <li v-for="c in HISTORY" :key="c.id" :class="{ on: activeConv === c.id }" @click="openConv(c.id, c.title)">
          <span>{{ c.title }}</span><em>{{ c.time }}</em>
        </li>
      </ul>
      <div class="conv-foot">
        <span class="dot"></span>Dify Chatflow · 演示剧本
        <small>接口就绪后切换为真实对话</small>
      </div>
    </aside>

    <section class="chat">
      <div class="ctx">
        <span class="ctx-l">本次对话的分析范围</span>
        <span v-for="c in ctx" :key="c.k" class="ctx-chip"><em>{{ c.k }}</em>{{ c.v }}</span>
        <span class="ctx-hint">随顶部筛选同步，作为输入传给智能体</span>
      </div>

      <div ref="scroller" class="msgs">
        <div v-if="!messages.length" class="empty">
          <h2>想了解什么？</h2>
          <p>用一句话描述你的问题，总控智能体会调度数据、发现线索、研判风险并给出建议。</p>
          <div class="quick">
            <button v-for="q in QUICK" :key="q" @click="send(q)">{{ q }}</button>
          </div>
        </div>
        <template v-for="(m, i) in messages" :key="i">
          <div v-if="m.role === 'user'" class="u"><p>{{ m.text }}</p></div>
          <article v-else class="a">
            <div class="a-h"><span class="mark"></span><b>总控智能体</b><em v-if="!m.done" class="typing">正在分析<i></i><i></i><i></i></em></div>
            <RichBlocks :blocks="m.blocks!" compact />
            <footer v-if="m.done" class="a-f">
              <button :class="{ on: m.feedback === 'up' }" @click="feedback(m, 'up')">有用</button>
              <button :class="{ on: m.feedback === 'down' }" @click="feedback(m, 'down')">需改进</button>
              <span class="sp"></span>
              <button @click="ElMessage.success('已复制')">复制</button>
              <button class="primary" @click="toReport(m)">存为报告</button>
            </footer>
          </article>
        </template>
      </div>

      <div class="composer">
        <textarea v-model="input" rows="2" placeholder="例如：研判广东基孔肯雅热的风险，并给出处置建议" @keydown.enter.exact.prevent="send()"></textarea>
        <button v-if="running" class="send stop" @click="stop">停止</button>
        <button v-else class="send" :disabled="!input.trim()" @click="send()">发送</button>
      </div>
    </section>

    <aside class="trace">
      <div class="trace-h"><b>执行过程</b><em class="num" v-if="logs.length">{{ elapsed }} s</em></div>
      <ol class="rail">
        <li v-for="(s, i) in STAGES" :key="s.key" :class="stageState[i]">
          <span class="n num">{{ String(i + 1).padStart(2, '0') }}</span>
          <div class="body">
            <b>{{ s.name }}</b>
            <small>{{ s.desc }}</small>
            <ul v-if="logs.some((l) => l.stage === i)" class="logs">
              <li v-for="(l, k) in logs.filter((x) => x.stage === i)" :key="k">{{ l.text }}</li>
            </ul>
          </div>
        </li>
      </ol>
      <div class="trace-h ev-h"><b>依据</b><em>{{ citations.length ? `${citations.length} 条` : '回答完成后显示' }}</em></div>
      <ul class="cites">
        <li v-for="c in citations" :key="c.id">
          <div class="c-h"><sup>{{ c.id }}</sup><span>{{ c.kind }}</span><SourceBadge :source="c.source" /></div>
          <p>{{ c.title }}</p>
          <small>{{ c.meta }}</small>
        </li>
      </ul>
    </aside>
  </div>
</template>

<style scoped>
.agent { display: grid; grid-template-columns: 232px minmax(0, 1fr) 340px; height: calc(100vh - 57px - 51px); min-height: 640px; min-width: 1280px; }
.convs { border-right: 1px solid var(--line); padding: 14px 12px; display: flex; flex-direction: column; }
.new { height: 32px; border: 1px solid var(--ink); background: var(--ink); color: #fff; border-radius: 6px; cursor: pointer; font-size: 13px; }
.convs h4 { margin: 18px 4px 6px; font-size: 12px; color: var(--ink-3); font-weight: 500; }
.convs ul { list-style: none; margin: 0; padding: 0; }
.convs li { padding: 8px; border-radius: 6px; cursor: pointer; display: flex; flex-direction: column; gap: 2px; }
.convs li:hover, .convs li.on { background: var(--track); }
.convs li span { font-size: 12.5px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.convs li em { font-style: normal; font-size: 11px; color: var(--ink-3); }
.conv-foot { margin-top: auto; font-size: 11.5px; color: var(--ink-2); display: flex; flex-wrap: wrap; align-items: center; gap: 6px; }
.conv-foot .dot { width: 7px; height: 7px; border-radius: 50%; background: var(--watch); }
.conv-foot small { width: 100%; color: var(--ink-3); }

.chat { display: flex; flex-direction: column; min-height: 0; }
.ctx { display: flex; align-items: center; gap: 8px; padding: 10px 20px; border-bottom: 1px solid var(--line-soft); flex-wrap: wrap; }
.ctx-l { font-size: 12px; color: var(--ink-3); }
.ctx-chip { font-size: 12px; background: var(--track); border-radius: 4px; padding: 2px 8px; }
.ctx-chip em { font-style: normal; color: var(--ink-3); margin-right: 6px; }
.ctx-hint { margin-left: auto; font-size: 11px; color: var(--ink-3); }
.msgs { flex: 1; overflow-y: auto; padding: 20px 40px; display: flex; flex-direction: column; gap: 18px; }
.empty { margin: auto; max-width: 560px; text-align: center; }
.empty h2 { font-size: 22px; font-weight: 600; margin: 0 0 6px; }
.empty p { color: var(--ink-2); margin: 0 0 18px; }
.quick { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }
.quick button { text-align: left; border: 1px solid var(--line); background: var(--bg); border-radius: 8px; padding: 10px 12px; font-size: 13px; cursor: pointer; color: var(--ink); }
.quick button:hover { border-color: var(--ink); }
.u { align-self: flex-end; max-width: 70%; }
.u p { margin: 0; background: var(--ink); color: #fff; padding: 9px 14px; border-radius: 12px 12px 2px 12px; font-size: 13.5px; }
.a { max-width: 760px; }
.a-h { display: flex; align-items: center; gap: 8px; margin-bottom: 6px; font-size: 12.5px; }
.mark { width: 18px; height: 18px; border-radius: 5px; background: var(--ink); box-shadow: inset 0 0 0 4px var(--ink), inset 0 0 0 6px var(--alert); }
.typing { font-style: normal; color: var(--ink-3); display: inline-flex; align-items: center; gap: 2px; }
.typing i { width: 3px; height: 3px; border-radius: 50%; background: var(--ink-3); animation: blink 1s infinite; }
.typing i:nth-child(2) { animation-delay: .2s; } .typing i:nth-child(3) { animation-delay: .4s; }
@keyframes blink { 50% { opacity: .2; } }
.a-f { display: flex; gap: 6px; margin-top: 10px; padding-top: 10px; border-top: 1px solid var(--line-soft); }
.a-f button { border: 1px solid var(--line); background: var(--bg); border-radius: 6px; padding: 3px 10px; font-size: 12px; cursor: pointer; color: var(--ink-2); }
.a-f button.on { border-color: var(--ink); color: var(--ink); }
.a-f button.primary { border-color: var(--ink); background: var(--ink); color: #fff; }
.a-f .sp { flex: 1; }
.composer { border-top: 1px solid var(--line); padding: 12px 20px 16px; display: flex; gap: 10px; align-items: flex-end; }
.composer textarea { flex: 1; resize: none; border: 1px solid var(--line); border-radius: 8px; padding: 9px 12px; font: inherit; font-size: 13.5px; outline: none; }
.composer textarea:focus { border-color: var(--ink); }
.send { height: 38px; padding: 0 18px; border-radius: 8px; border: 1px solid var(--ink); background: var(--ink); color: #fff; cursor: pointer; }
.send:disabled { opacity: .35; cursor: not-allowed; }
.send.stop { background: var(--bg); color: var(--ink); }

.trace { border-left: 1px solid var(--line); padding: 14px 16px; overflow-y: auto; }
.trace-h { display: flex; justify-content: space-between; align-items: baseline; font-size: 13px; margin-bottom: 10px; }
.trace-h em { font-style: normal; font-size: 11.5px; color: var(--ink-3); }
.ev-h { margin-top: 18px; padding-top: 14px; border-top: 1px solid var(--line-soft); }
.rail { list-style: none; margin: 0; padding: 0; position: relative; }
.rail > li { display: grid; grid-template-columns: 30px 1fr; gap: 8px; position: relative; padding-bottom: 14px; }
.rail > li:not(:last-child)::before { content: ''; position: absolute; left: 13px; top: 26px; bottom: 0; width: 1px; background: var(--line); }
.rail > li.done:not(:last-child)::before { background: var(--ink); }
.n { width: 27px; height: 27px; border-radius: 50%; border: 1px solid var(--line); display: flex; align-items: center; justify-content: center; font-size: 11px; color: var(--ink-3); background: var(--bg); position: relative; z-index: 1; }
.rail li.run .n { border-color: var(--alert); color: var(--alert); box-shadow: 0 0 0 4px rgba(229, 72, 77, .12); }
.rail li.done .n { background: var(--ink); border-color: var(--ink); color: #fff; }
.body b { font-size: 13px; display: block; margin-top: 3px; }
.rail li.idle .body b { color: var(--ink-3); }
.body small { display: block; font-size: 11.5px; color: var(--ink-3); line-height: 1.5; }
.logs { list-style: none; margin: 6px 0 0; padding: 0; }
.logs li { font-size: 11.5px; color: var(--ink-2); padding: 3px 0 3px 10px; border-left: 2px solid var(--line); margin: 2px 0; line-height: 1.5; }
.cites { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 8px; }
.cites li { border: 1px solid var(--line); border-radius: 8px; padding: 8px 10px; }
.c-h { display: flex; align-items: center; gap: 6px; font-size: 11.5px; color: var(--ink-2); }
.c-h sup { font-size: 10px; color: var(--primary); background: #EEF0F8; border-radius: 3px; padding: 0 4px; }
.c-h :deep(.badge) { margin-left: auto; }
.cites p { margin: 4px 0 2px; font-size: 12.5px; line-height: 1.5; }
.cites small { font-size: 11px; color: var(--ink-3); }
</style>
