<script setup lang="ts">
import { getSurges } from '@/api/endpoints'
import type { Surge } from '@/api/types'
import ChartCard from '@/components/common/ChartCard.vue'
import { useAsync } from '@/composables/useAsync'
import { useFiltersStore } from '@/stores/filters'
import { formatPct } from '@/utils/format'

const filters = useFiltersStore()
const { data, meta: m, loading, error, reload } = useAsync((signal) => getSurges(filters.params(), signal), () => filters.params(),
  { datasets: ['daily_count'] }, { debounceMs: 150 })

function focus(s: Surge) {
  if (s.province) filters.setProvince(s.province)
  else filters.setCountry(s.country)
  filters.pathogens = [s.pathogen]
}
</script>

<template>
  <ChartCard title="声量突增" subtitle="近7日 vs 前28日趋势外推" :source="m?.source" :note="m?.note" :loading="loading" :error="error"
    :has-data="!!data" :empty="!!data && !data.length" empty-text="当前范围内未检测到声量突增" @retry="reload">
    <ul class="surges">
      <li v-for="s in data" :key="`${s.country}-${s.province}-${s.pathogen}`" class="surge-row" @click="focus(s)">
        <span class="ic" aria-hidden="true">▲</span>
        <span class="where">{{ s.province_name ?? s.country_name }}</span>
        <span class="what">{{ s.pathogen_name }}</span>
        <span class="ratio num">{{ formatPct(s.ratio - 1) }}</span>
        <span class="z num">z={{ s.z.toFixed(1) }}</span>
      </li>
    </ul>
  </ChartCard>
</template>

<style scoped>
.surges { list-style: none; margin: 0; padding: 0; max-height: 252px; overflow-y: auto; }
.surge-row { display: grid; grid-template-columns: 14px 1fr 1fr auto 52px; gap: 8px; align-items: center; padding: 7px 4px; border-top: 1px solid var(--line-soft); cursor: pointer; font-size: 12px; }
.surge-row:first-child { border-top: none; }
.surge-row:hover { background: var(--track); }
.ic { color: var(--alert); font-size: 10px; }
.where { font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.what { color: var(--ink-2); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.ratio { color: var(--alert); font-weight: 600; text-align: right; }
.z { color: var(--ink-3); text-align: right; }
</style>
