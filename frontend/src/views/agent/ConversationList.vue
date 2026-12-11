<script setup lang="ts">
import { ref } from 'vue'
import type { Conversation } from '@/api/agent'

const props = defineProps<{
  items: Conversation[]
  activeId: string | null
  hasMore: boolean
  status: { ok: boolean; text: string }
  /** 正在运行的对话：不显示删除 */
  lockedId: string | null
  deletingId: string | null
}>()
const emit = defineEmits<{ new: []; open: [id: string]; more: []; remove: [id: string] }>()

/** 正在这一行里确认删除的对话 */
const confirmId = ref<string | null>(null)

function onRow(id: string) {
  if (id === confirmId.value || id === props.deletingId) return
  confirmId.value = null
  emit('open', id)
}

function confirmRemove(id: string) {
  confirmId.value = null
  emit('remove', id)
}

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
      <li
        v-for="c in items" :key="c.id" :title="c.name"
        :class="{ on: c.id === activeId, confirming: c.id === confirmId, deleting: c.id === deletingId }"
        @click="onRow(c.id)"
      >
        <template v-if="c.id === confirmId">
          <p class="ask">删除后所有人都看不到这条对话，且无法恢复。</p>
          <div class="acts">
            <button class="yes" @click.stop="confirmRemove(c.id)">删除</button>
            <button class="no" @click.stop="confirmId = null">取消</button>
          </div>
        </template>
        <template v-else>
          <span>{{ c.name }}</span><em class="num">{{ c.id === deletingId ? '正在删除…' : when(c.updated_at) }}</em>
          <button
            v-if="c.id !== lockedId && c.id !== deletingId" class="del" title="删除这条对话"
            @click.stop="confirmId = c.id"
          >删除</button>
        </template>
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
.list li { padding: 8px; border-radius: 6px; cursor: pointer; display: flex; flex-direction: column; gap: 2px; position: relative; }
.list li > span { padding-right: 34px; }
.list li .del { position: absolute; right: 6px; top: 50%; transform: translateY(-50%); opacity: 0; border: 0; background: none; color: var(--ink-3); font-size: 11.5px; padding: 2px 5px; border-radius: 4px; cursor: pointer; }
.list li:hover .del, .list li.on .del, .list li .del:focus-visible { opacity: 1; }
.list li .del:hover { color: var(--alert); background: var(--bg); }
.list li.confirming { background: var(--track); cursor: default; }
.list li.deleting { opacity: .5; cursor: default; }
.ask { margin: 0; font-size: 12px; color: var(--ink-2); line-height: 1.5; }
.acts { display: flex; gap: 6px; margin-top: 6px; }
.acts button { height: 24px; padding: 0 10px; border-radius: 5px; font-size: 12px; cursor: pointer; border: 1px solid var(--line); background: var(--bg); color: var(--ink); }
.acts .yes { border-color: var(--alert); background: var(--alert); color: var(--bg); }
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
