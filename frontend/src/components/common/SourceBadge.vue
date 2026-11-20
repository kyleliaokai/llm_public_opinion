<script setup lang="ts">
import type { Source } from '@/api/types'
defineProps<{ source: Source }>()
const LABEL: Record<Source, string> = { real: '真实', mock: '模拟', mixed: '混合' }
</script>

<template>
  <span class="badge" :class="source" :title="source === 'mock' ? '该数据为模拟数据，真实数据接入后自动切换' : undefined">{{ LABEL[source] }}</span>
</template>

<style scoped>
.badge { font-size: 10px; font-weight: 500; padding: 1px 6px; border-radius: 4px; line-height: 16px; white-space: nowrap; }
.real { color: var(--real-fg); background: var(--real-bg); }
.mock { color: var(--mock-fg); background: var(--mock-bg); }
.mixed { color: var(--ink-2); background: var(--track); }
</style>
