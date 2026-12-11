<script setup lang="ts">
import { computed, nextTick, ref } from 'vue'
import { renderAnswer } from '@/agent/markdown'
import type { UiTurn } from '@/agent/reducer'

const props = defineProps<{ turn: UiTurn; selected: boolean }>()
const emit = defineEmits<{
  select: []
  feedback: [rating: 'like' | 'dislike' | null, content?: string]
  copy: []
  retry: []
}>()

const html = computed(() => renderAnswer(props.turn.answer, props.turn.files))
const done = computed(() => props.turn.status === 'succeeded' || props.turn.status === 'stopped')

// 「需改进」先展开意见输入框，提交时才发送；已是「需改进」时再点即取消
const composing = ref(false)
const note = ref('')
const noteInput = ref<HTMLInputElement>()

function like() {
  composing.value = false
  emit('feedback', props.turn.feedback === 'like' ? null : 'like')
}

function dislike() {
  if (props.turn.feedback === 'dislike') {
    composing.value = false
    emit('feedback', null)
  } else {
    composing.value = !composing.value
    if (composing.value) nextTick(() => noteInput.value?.focus())
  }
}

function submitNote() {
  emit('feedback', 'dislike', note.value.trim() || undefined)
  composing.value = false
  note.value = ''
}
</script>

<template>
  <div class="turn" :data-key="turn.key">
    <div class="u"><p>{{ turn.query }}</p></div>
    <article class="a" :class="{ sel: selected }" @click="emit('select')">
      <div class="a-h">
        <span class="mark"></span><b>智能体</b>
        <em v-if="turn.status === 'running'" class="typing">正在分析<i></i><i></i><i></i></em>
      </div>
      <p v-if="turn.status === 'running' && turn.progress" class="progress">{{ turn.progress }}</p>
      <!-- renderAnswer 关闭了 HTML，输出可安全用于 v-html -->
      <div v-if="turn.answer" class="md" v-html="html"></div>
      <p v-if="turn.status === 'stopped'" class="stopped">已停止生成</p>
      <div v-if="turn.status === 'failed'" class="failed">
        <span>{{ turn.error || '运行失败' }}</span>
        <button @click.stop="emit('retry')">重试</button>
      </div>
      <footer v-if="done && turn.answer" class="a-f">
        <template v-if="turn.id">
          <button :class="{ on: turn.feedback === 'like' }" @click="like">有用</button>
          <button :class="{ on: turn.feedback === 'dislike' || composing }" @click="dislike">需改进</button>
        </template>
        <span class="sp"></span>
        <button @click="emit('copy')">复制</button>
      </footer>
      <form v-if="composing" class="note" @submit.prevent="submitNote">
        <input ref="noteInput" v-model="note" placeholder="哪里需要改进？可不填" maxlength="500" />
        <button type="submit">提交</button>
      </form>
    </article>
  </div>
</template>

<style scoped>
.turn { display: flex; flex-direction: column; gap: 18px; }
.u { align-self: flex-end; max-width: 70%; }
.u p { margin: 0; background: var(--ink); color: var(--bg); padding: 9px 14px; border-radius: 12px 12px 2px 12px; font-size: 13.5px; white-space: pre-wrap; word-break: break-word; }
.a { max-width: 760px; padding-left: 14px; margin-left: -16px; border-left: 2px solid transparent; }
.a.sel { border-left-color: var(--ink); }
.a-h { display: flex; align-items: center; gap: 8px; margin-bottom: 6px; font-size: 12.5px; }
.mark { width: 18px; height: 18px; border-radius: 5px; background: var(--ink); box-shadow: inset 0 0 0 4px var(--ink), inset 0 0 0 6px var(--alert); }
.typing { font-style: normal; color: var(--ink-3); display: inline-flex; align-items: center; gap: 2px; }
.typing i { width: 3px; height: 3px; border-radius: 50%; background: var(--ink-3); animation: blink 1s infinite; }
.typing i:nth-child(2) { animation-delay: .2s; } .typing i:nth-child(3) { animation-delay: .4s; }
@keyframes blink { 50% { opacity: .2; } }
.progress { margin: 4px 0; font-size: 12.5px; color: var(--ink-2); padding-left: 10px; border-left: 2px solid var(--line); }
.stopped { margin: 8px 0 0; font-size: 12px; color: var(--ink-3); }
.failed { margin-top: 8px; display: flex; align-items: center; gap: 10px; font-size: 12.5px; color: var(--alert); }
.failed button { border: 1px solid var(--line); background: var(--bg); border-radius: 6px; padding: 3px 10px; font-size: 12px; cursor: pointer; color: var(--ink); flex: none; }

.md { font-size: 13.5px; line-height: 1.7; overflow-wrap: anywhere; }
.md :deep(:is(p, h1, h2, h3, h4, ul, ol, table):first-child) { margin-top: 0; }
.md :deep(p) { margin: 6px 0; }
.md :deep(h1), .md :deep(h2), .md :deep(h3), .md :deep(h4) { font-size: 14.5px; font-weight: 600; margin: 14px 0 6px; }
.md :deep(ul), .md :deep(ol) { margin: 6px 0; padding-left: 20px; }
.md :deep(li) { margin: 3px 0; }
.md :deep(strong) { font-weight: 600; }
.md :deep(blockquote) { margin: 8px 0; padding-left: 10px; border-left: 2px solid var(--line); color: var(--ink-2); }
.md :deep(code) { font-size: 12px; background: var(--track); border-radius: 4px; padding: 1px 4px; }
.md :deep(hr) { border: none; border-top: 1px solid var(--line-soft); margin: 12px 0; }
.md :deep(a:not(.file-card)) { color: var(--primary); text-decoration: underline; text-underline-offset: 2px; }
.md :deep(.tbl) { width: 100%; border-collapse: collapse; font-size: 12.5px; margin: 8px 0; }
.md :deep(.tbl th) { text-align: left; font-weight: 500; color: var(--ink-2); border-bottom: 1px solid var(--line); padding: 6px 8px; }
.md :deep(.tbl td) { border-bottom: 1px solid var(--line-soft); padding: 6px 8px; }
.md :deep(img) { display: block; max-width: 100%; height: auto; margin: 8px 0; border: 1px solid var(--line-soft); border-radius: 8px; }
.md :deep(.file-card) { display: inline-flex; align-items: center; gap: 12px; min-width: 300px; margin: 4px 0; padding: 10px 14px; border: 1px solid var(--line); border-radius: 8px; color: var(--ink); }
.md :deep(.file-card:hover) { border-color: var(--ink); }
.md :deep(.file-card::before) {
  content: ''; flex: none; width: 22px; height: 28px; border: 1px solid var(--ink-3); border-radius: 3px;
  background:
    linear-gradient(var(--ink-3), var(--ink-3)) 5px 8px / 10px 1px no-repeat,
    linear-gradient(var(--ink-3), var(--ink-3)) 5px 12px / 10px 1px no-repeat,
    linear-gradient(var(--ink-3), var(--ink-3)) 5px 16px / 6px 1px no-repeat;
}
.md :deep(.file-name) { font-weight: 500; }
.md :deep(.file-size) { margin-left: auto; padding-left: 12px; font-size: 12px; color: var(--ink-3); }
.md :deep(.file-card::after) { content: '下载'; font-size: 12px; color: var(--ink-2); }

.a-f { display: flex; gap: 6px; margin-top: 10px; padding-top: 10px; border-top: 1px solid var(--line-soft); }
.a-f button, .note button { border: 1px solid var(--line); background: var(--bg); border-radius: 6px; padding: 3px 10px; font-size: 12px; cursor: pointer; color: var(--ink-2); }
.a-f button.on { border-color: var(--ink); color: var(--ink); }
.a-f .sp { flex: 1; }
.note { display: flex; gap: 6px; margin-top: 8px; }
.note input { flex: 1; height: 28px; border: 1px solid var(--line); border-radius: 6px; padding: 0 10px; font: inherit; font-size: 12.5px; outline: none; }
.note input:focus { border-color: var(--ink); }
.note button { border-color: var(--ink); color: var(--ink); }
</style>
