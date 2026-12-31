<script setup lang="ts">
import type { EChartsOption } from 'echarts'
import { computed } from 'vue'
import { useOverviewTrend } from './useOverviewTrend'
import EChart from '@/components/charts/EChart.vue'
import ChartCard from '@/components/common/ChartCard.vue'
import { useMetaStore } from '@/stores/meta'
import { useFiltersStore } from '@/stores/filters'
import { foldSeries } from '@/utils/colors'
import { formatVolume } from '@/utils/format'

defineProps<{ expanded?: boolean }>()
const meta = useMetaStore()
const filters = useFiltersStore()
const { data, meta: m, loading, error, reload } = useOverviewTrend()

const slices = computed(() => {
  if (!data.value) return []
  const folded = foldSeries(data.value.series, meta.pathogens, filters.pathogens)
  const rows = folded.map((s) => ({ key: s.key, name: s.name, color: s.color, value: s.values.reduce((a, b) => a + b, 0) }))
    .filter((r) => r.value > 0)
  const total = rows.reduce((a, r) => a + r.value, 0)
  return rows.map((r) => ({ ...r, pct: total ? r.value / total : 0 }))
})
const total = computed(() => slices.value.reduce((a, s) => a + s.value, 0))
const single = computed(() => slices.value.length === 1)

const option = computed<EChartsOption>(() => ({
  tooltip: { trigger: 'item', formatter: (p: any) => `${p.name}&nbsp;&nbsp;${formatVolume(p.value)} 条（${p.percent}%）` },
  series: [{
    type: 'pie', radius: ['62%', '88%'], center: ['50%', '50%'], avoidLabelOverlap: false, label: { show: false },
    itemStyle: { borderColor: '#FFFFFF', borderWidth: 2 },
    data: slices.value.map((s) => ({ name: s.name, value: s.value, itemStyle: { color: s.color } })),
  }],
}))
</script>

<template>
  <ChartCard title="病原构成" subtitle="声量占比" :source="m?.source" :note="m?.note" :loading="loading" :error="error"
    :has-data="!!data" :empty="!slices.length" @retry="reload">
    <div v-if="single" class="hero" :class="{ 'hero-centered': expanded }">
      <i class="sw" :style="{ background: slices[0].color }"></i>
      <span class="hero-name">{{ slices[0].name }}</span>
      <span class="hero-number num">{{ formatVolume(slices[0].value) }}</span>
      <small>条</small>
    </div>
    <div v-else class="donut-wrap" :class="{ expanded }">
      <div class="donut">
        <EChart :option="option" :height="expanded ? '144px' : '112px'" />
        <div class="center num"><b>{{ formatVolume(total) }}</b><small>总声量</small></div>
      </div>
      <ul class="legend">
        <li v-for="s in slices" :key="s.key" class="legend-row">
          <i :style="{ background: s.color }"></i>
          <span class="nm" :title="s.name">{{ s.name }}</span>
          <span class="pct num">{{ (s.pct * 100).toFixed(1) }}%</span>
          <span class="val num">{{ formatVolume(s.value) }}</span>
        </li>
      </ul>
    </div>
  </ChartCard>
</template>

<style scoped>
.donut-wrap { display: flex; gap: 12px; align-items: center; }
.donut { position: relative; width: 112px; flex-shrink: 0; }
.center { position: absolute; inset: 0; display: flex; flex-direction: column; align-items: center; justify-content: center; pointer-events: none; }
.center b { font-size: 15px; font-weight: 600; }
.center small { font-size: 10px; color: var(--ink-3); }
.legend { list-style: none; margin: 0; padding: 0; flex: 1; min-width: 0; }
.legend-row { display: grid; grid-template-columns: 8px minmax(0, 1fr) auto auto; gap: 6px; align-items: center; font-size: 12px; padding: 2px 0; }
.legend-row i { width: 8px; height: 8px; border-radius: 2px; }
.nm { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.donut-wrap .legend { font-size: 11.5px; }
.pct { color: var(--ink); font-weight: 500; }
.val { color: var(--ink-3); min-width: 40px; text-align: right; }
.hero { display: flex; align-items: baseline; gap: 8px; padding: 18px 4px; }
.hero .sw { width: 10px; height: 10px; border-radius: 2px; align-self: center; }
.hero-name { font-size: 13px; color: var(--ink-2); }
.hero-number { font-size: 34px; font-weight: 300; letter-spacing: -.5px; }
.hero small { color: var(--ink-3); }
.hero-centered { flex: 1; justify-content: center; align-items: center; }
.expanded { flex: 1; justify-content: center; gap: 12px; min-height: 0; }
.expanded .donut { width: 144px; }
.expanded .center b { font-size: 20px; }
.expanded .legend { flex: 0 1 230px; }
.expanded .legend-row { padding: 3px 0; gap: 6px; }
</style>
