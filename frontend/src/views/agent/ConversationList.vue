<script setup lang="ts">
import type { Conversation } from '@/api/agent'

defineProps<{
  items: Conversation[]
  activeId: string | null
  hasMore: boolean
  status: { ok: boolean; text: string }
}>()
const emit = defineEmits<{ new: []; open: [id: string]; more: [] }>()

const pad = (n: number) => String(n).padStart(2, '0')

function when(ts: number): string {
  const d = new Date(ts * 1000)
  const now = new Date()
  const today = d.getFullYear() === now.getFullYear() && d.getMonth() === now.getMonth() && d.getDate() === now.getDate()
  return today ? `${pad(d.getHours())}:${pad(d.getMinutes())}` : `${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
}
</script>

<template>
  <aside class="convs">
    <button class="new" @click="emit('new')">新建对话</button>
    <h4>对话记录</h4>
    <ul class="list">
      <li v-for="c in items" :key="c.id" :class="{ on: c.id === activeId }" :title="c.name" @click="emit('open', c.id)">
        <span>{{ c.name }}</span><em class="num">{{ when(c.updated_at) }}</em>
      </li>
      <li v-if="hasMore" class="more" @click="emit('more')">加载更多</li>
      <li v-if="!items.length && status.ok" class="none">还没有对话</li>
    </ul>
    <div class="conv-foot" :class="{ bad: !status.ok }">
      <span class="dot"></span><span class="txt">{{ status.text }}</span>
    </div>
  </aside>
</template>

<style scoped>
.convs { border-right: 1px solid var(--line); padding: 14px 12px; display: flex; flex-direction: column; min-height: 0; }
.new { height: 32px; border: 1px solid var(--ink); background: var(--ink); color: var(--bg); border-radius: 6px; cursor: pointer; font-size: 13px; flex: none; }
h4 { margin: 18px 4px 6px; font-size: 12px; color: var(--ink-3); font-weight: 500; }
.list { list-style: none; margin: 0 -4px; padding: 0 4px; flex: 1; min-height: 0; overflow-y: auto; }
.list li { padding: 8px; border-radius: 6px; cursor: pointer; display: flex; flex-direction: column; gap: 2px; }
.list li:hover, .list li.on { background: var(--track); }
.list li span { font-size: 12.5px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.list li em { font-style: normal; font-size: 11px; color: var(--ink-3); }
.list li.more { align-items: center; font-size: 12px; color: var(--ink-2); }
.list li.none { cursor: default; font-size: 12px; color: var(--ink-3); }
.list li.none:hover { background: none; }
.conv-foot { margin-top: 10px; padding-top: 10px; border-top: 1px solid var(--line-soft); font-size: 11.5px; color: var(--ink-2); display: flex; align-items: flex-start; gap: 6px; line-height: 1.45; }
.conv-foot .dot { width: 7px; height: 7px; border-radius: 50%; background: var(--real-fg); flex: none; margin-top: 5px; }
.conv-foot.bad .dot { background: var(--alert); }
.conv-foot .txt { word-break: break-all; }
</style>
