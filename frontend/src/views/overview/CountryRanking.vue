<script setup lang="ts">
import { computed } from 'vue'
import type { Source } from '@/api/types'
import ChartCard from '@/components/common/ChartCard.vue'
import { volumeBreaks, volumeColor } from '@/utils/colors'
import { formatVolume } from '@/utils/format'

interface Row { id: string; name: string; value: number; surge: boolean }
const props = defineProps<{ rows: Row[]; mode: 'world' | 'china'; selected: string | null; source?: Source; loading: boolean; error: string | null }>()
const emit = defineEmits<{ select: [id: string]; retry: [] }>()

const top = computed(() => props.rows.slice(0, 10))
const max = computed(() => Math.max(...top.value.map((r) => r.value), 1))
const breaks = computed(() => volumeBreaks(props.rows.map((r) => r.value)))
</script>

<template>
  <ChartCard :title="mode === 'china' ? '省份声量排行' : '国家声量排行'" subtitle="TOP10" :source="source" :loading="loading"
    :has-data="!!top.length" :error="error" :empty="!top.length" @retry="emit('retry')">
    <ol class="rank">
      <li v-for="(r, i) in top" :key="r.id" class="country-rank-row" :class="{ on: selected === r.id }" @click="emit('select', r.id)">
        <span class="n num">{{ i + 1 }}</span>
        <span class="nm">{{ r.name }}<em v-if="r.surge" title="声量突增">▲</em></span>
        <span class="bar"><i :style="{ width: (r.value / max) * 100 + '%', background: volumeColor(r.value, breaks) }"></i></span>
        <span class="v num">{{ formatVolume(r.value) }}</span>
      </li>
    </ol>
  </ChartCard>
</template>

<style scoped>
.rank { list-style: none; margin: 0; padding: 0; }
.country-rank-row { display: grid; grid-template-columns: 16px 64px 1fr 52px; gap: 8px; align-items: center; padding: 6px 4px; border-radius: 6px; cursor: pointer; font-size: 12px; }
.country-rank-row:hover { background: var(--track); }
.country-rank-row.on { background: var(--track); font-weight: 600; }
.n { color: var(--ink-3); font-size: 11px; }
.nm { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.nm em { font-style: normal; color: var(--alert); margin-left: 3px; font-size: 10px; }
.bar { height: 6px; background: var(--track); border-radius: 3px; overflow: hidden; }
.bar i { display: block; height: 100%; border-radius: 3px; }
.v { text-align: right; }
</style>
