<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, reactive, ref, watch } from 'vue'
import type { TraceNode } from '@/api/agent'
import type { UiTurn } from '@/agent/reducer'
import { formatOutput, typeLabel } from '@/agent/trace'

const props = defineProps<{ turn: UiTurn | null }>()

const live = computed(() => props.turn?.status === 'running')
const nodes = computed(() => props.turn?.trace?.nodes ?? [])

// 运行中每秒刷新一次总耗时
const now = ref(Date.now())
let timer: number | undefined
watch(live, (on) => {
  window.clearInterval(timer)
  timer = undefined
  if (on) {
    now.value = Date.now()
    timer = window.setInterval(() => { now.value = Date.now() }, 1000)
  }
}, { immediate: true })
onBeforeUnmount(() => window.clearInterval(timer))

const summary = computed(() => {
  const t = props.turn
  if (!t) return ''
  const secs = live.value ? Math.max(0, now.value - t.startedAt) / 1000 : t.trace?.elapsed_s ?? null
  const tokens = t.trace?.total_tokens || nodes.value.reduce((s, n) => s + (n.tokens ?? 0), 0)
  const parts: string[] = []
  if (secs !== null) parts.push(`${secs.toFixed(1)} s`)
  if (tokens) parts.push(`${tokens.toLocaleString('en-US')} tokens`)
  return parts.join(' · ')
})

const emptyText = computed(() => {
  const t = props.turn
  if (!t) return '提问后这里会显示 Dify 的执行过程'
  if (live.value) return '等待 Dify 开始执行…'
  if (t.trace || t.id === null) return '这次运行没有执行过程记录'
  return '这条回答不是通过本系统生成的，没有执行过程记录'
})

// 回答已结束但节点仍是 running（本地中止、连接中断）时，按已停止显示
const stateOf = (n: TraceNode) => (n.status === 'running' && !live.value ? 'stopped' : n.status)

// 用户点过就以点击为准，否则用默认值
const nodeChoice = reactive(new Map<string, boolean>())
const fieldChoice = reactive(new Map<string, boolean>())

// 大模型节点有输出后默认展开，直接看到它写的文字；其余节点点开才看输出
const nodeOpen = (n: TraceNode) => nodeChoice.get(n.id) ?? (n.node_type === 'llm' && Object.keys(n.outputs).length > 0)

// 大模型节点只展开 text，其他字段收起；其余节点的字段全部展开
const fieldOpen = (n: TraceNode, key: string) =>
  fieldChoice.get(`${n.id}:${key}`) ?? (n.node_type !== 'llm' || key === 'text')

// 运行中新节点出现时，若停留在底部则跟随滚动
const panel = ref<HTMLElement>()
watch(() => nodes.value.length, () => {
  const el = panel.value
  if (!live.value || !el) return
  const atBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 80
  if (atBottom) nextTick(() => { el.scrollTop = el.scrollHeight })
})
</script>

<template>
  <aside ref="panel" class="trace">
    <div class="trace-h"><b>执行过程</b><em class="num">{{ summary }}</em></div>
    <p v-if="!nodes.length" class="none">{{ emptyText }}</p>
    <ol v-else class="rail">
      <li v-for="n in nodes" :key="n.id" :class="stateOf(n)">
        <span class="n"><i></i></span>
        <div class="body">
          <button class="row" :aria-expanded="nodeOpen(n)" @click="nodeChoice.set(n.id, !nodeOpen(n))">
            <b>{{ n.title }}</b>
            <span class="tag">{{ typeLabel(n.node_type) }}</span>
            <em v-if="n.elapsed_s !== null" class="t num">{{ n.elapsed_s.toFixed(1) }} s</em>
          </button>
          <small v-if="n.progress" class="prog">{{ n.progress }}</small>
          <small v-if="n.error" class="err">{{ n.error }}</small>
          <div v-if="nodeOpen(n)" class="outs">
            <span v-if="!Object.keys(n.outputs).length" class="empty-out">{{ n.status === 'running' ? '运行中，暂无输出' : '没有输出' }}</span>
            <div v-for="(v, k) in n.outputs" :key="k" class="field">
              <button class="key" @click="fieldChoice.set(`${n.id}:${k}`, !fieldOpen(n, k))">
                <i :class="{ on: fieldOpen(n, k) }"></i>{{ k }}<small v-if="!v">空</small>
              </button>
              <pre v-if="v && fieldOpen(n, k)">{{ formatOutput(v).text }}</pre>
            </div>
          </div>
        </div>
      </li>
    </ol>
  </aside>
</template>

<style scoped>
.trace { border-left: 1px solid var(--line); padding: 14px 16px; overflow-y: auto; min-height: 0; }
.trace-h { display: flex; justify-content: space-between; align-items: baseline; font-size: 13px; margin-bottom: 12px; }
.trace-h em { font-style: normal; font-size: 11.5px; color: var(--ink-3); }
.none { margin: 24px 0; font-size: 12px; color: var(--ink-3); line-height: 1.6; }

.rail { list-style: none; margin: 0; padding: 0; }
.rail > li { display: grid; grid-template-columns: 20px minmax(0, 1fr); gap: 10px; position: relative; padding-bottom: 10px; }
/* 竖线从本节点圆心连到下一节点圆心，从图标背后穿过 */
.rail > li:not(:last-child)::before { content: ''; position: absolute; left: 9.5px; top: 10px; bottom: -10px; width: 1px; background: var(--line); }
.rail > li.succeeded:not(:last-child)::before { background: var(--ink); }
.n { width: 20px; height: 20px; border-radius: 50%; display: flex; align-items: center; justify-content: center; position: relative; z-index: 1; }
.running .n { background: var(--bg); border: 1.5px solid var(--alert); animation: pulse 1.4s ease-in-out infinite; }
@keyframes pulse {
  0%, 100% { box-shadow: 0 0 0 3px color-mix(in srgb, var(--alert) 14%, transparent); }
  50% { box-shadow: 0 0 0 6px color-mix(in srgb, var(--alert) 6%, transparent); }
}
.succeeded .n i { width: 10px; height: 10px; border-radius: 50%; background: var(--ink); }
.failed .n { background: var(--bg); border: 1.5px solid var(--alert); }
.failed .n i { position: relative; width: 10px; height: 10px; }
.failed .n i::before, .failed .n i::after { content: ''; position: absolute; left: 4.25px; top: -1px; width: 1.5px; height: 12px; background: var(--alert); transform: rotate(45deg); }
.failed .n i::after { transform: rotate(-45deg); }
.stopped .n i { width: 9px; height: 9px; border-radius: 1px; background: var(--ink-3); }

.row { all: unset; box-sizing: border-box; width: 100%; min-height: 20px; display: flex; align-items: baseline; gap: 6px; cursor: pointer; }
.row:focus-visible { outline: 1px solid var(--ink); outline-offset: 2px; border-radius: 2px; }
.row b { font-size: 12.5px; font-weight: 500; line-height: 20px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; min-width: 0; }
.row:hover b { text-decoration: underline; text-underline-offset: 3px; text-decoration-color: var(--ink-3); }
.stopped .row b, .running .row b { color: var(--ink-2); }
.tag { flex: none; font-size: 10.5px; color: var(--ink-3); background: var(--track); border-radius: 3px; padding: 0 5px; line-height: 16px; }
.t { flex: none; margin-left: auto; font-style: normal; font-size: 11px; color: var(--ink-3); }
.prog, .err { display: block; margin-top: 2px; font-size: 11.5px; line-height: 1.5; color: var(--ink-2); }
.err { color: var(--alert); }

.outs { margin-top: 6px; display: flex; flex-direction: column; gap: 4px; }
.empty-out { font-size: 11.5px; color: var(--ink-3); }
.key { all: unset; cursor: pointer; display: inline-flex; align-items: center; gap: 5px; font-size: 11px; color: var(--ink-2); font-family: ui-monospace, SFMono-Regular, Menlo, monospace; }
.key i { width: 0; height: 0; border-left: 4px solid var(--ink-3); border-top: 3px solid transparent; border-bottom: 3px solid transparent; transition: transform .12s; }
.key i.on { transform: rotate(90deg); }
.key small { font-family: var(--font); color: var(--ink-3); }
.field pre {
  margin: 3px 0 4px; max-height: 220px; overflow: auto; padding: 6px 8px; background: var(--track); border-radius: 6px;
  font-size: 11px; line-height: 1.5; white-space: pre-wrap; word-break: break-all; color: var(--ink);
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
}
</style>
