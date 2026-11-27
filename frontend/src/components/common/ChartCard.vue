<script setup lang="ts">
import type { Source } from '@/api/types'
import SourceBadge from './SourceBadge.vue'

withDefaults(defineProps<{
  title: string
  subtitle?: string
  source?: Source
  note?: string | null
  loading?: boolean
  hasData?: boolean
  error?: string | null
  empty?: boolean
  emptyText?: string
}>(), { emptyText: '当前筛选范围内暂无数据' })
defineEmits<{ retry: [] }>()
</script>

<template>
  <section class="card">
    <header class="card-h">
      <h3>{{ title }}</h3>
      <em v-if="subtitle">{{ subtitle }}</em>
      <span class="sp"></span>
      <slot name="actions" />
      <SourceBadge v-if="source" :source="source" />
    </header>
    <p v-if="note" class="card-note">{{ note }}</p>
    <p v-if="hasData && (loading || error)" class="card-note" role="status">
      {{ loading ? '正在更新，当前显示上次结果' : `更新失败，保留上次结果：${error}` }}
    </p>
    <div class="card-b">
      <div v-if="error && !hasData" class="state err">
        <span>加载失败：{{ error }}</span>
      </div>
      <div v-else-if="empty && !loading" class="state">{{ emptyText }}</div>
      <template v-else>
        <slot />
        <div v-if="loading && !hasData" class="loading"><span class="spinner"></span></div>
      </template>
    </div>
  </section>
</template>

<style scoped>
.card { border: 1px solid var(--line); border-radius: var(--radius); background: var(--bg); display: flex; flex-direction: column; min-width: 0; }
.card-h { display: flex; align-items: center; gap: 8px; padding: 12px 14px 0; }
.card-h h3 { margin: 0; font-size: 13px; font-weight: 600; }
.card-h em { font-style: normal; font-size: 11px; color: var(--ink-3); }
.sp { flex: 1; }
.card-note { margin: 4px 14px 0; font-size: 11px; color: var(--mock-fg); }
.card-b { position: relative; padding: 10px 14px 14px; flex: 1; min-height: 0; display: flex; flex-direction: column; }
.state { flex: 1; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 8px; min-height: 120px; color: var(--ink-3); font-size: 12px; text-align: center; }
.state.err { color: var(--alert); }
.state button { border: 1px solid var(--line); background: var(--bg); border-radius: 6px; padding: 3px 12px; cursor: pointer; color: var(--ink); }
.loading { position: absolute; inset: 0; background: rgba(255, 255, 255, .6); display: flex; align-items: center; justify-content: center; }
.spinner { width: 18px; height: 18px; border: 2px solid var(--line); border-top-color: var(--ink); border-radius: 50%; animation: spin .8s linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }
</style>
