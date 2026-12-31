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

const meta = useMetaStore()
const filters = useFiltersStore()
const { data, meta: m, loading, error, reload } = useOverviewTrend()

const series = computed(() => (data.value ? foldSeries(data.value.series, meta.pathogens, filters.pathogens) : []))
const empty = computed(() => !series.value.some((s) => s.values.some((v) => v > 0)))

const option = computed<EChartsOption>(() => {
  const d = data.value
  const labels = d?.dates.map((x) => (d.granularity === 'week' ? `${x.slice(5)}周` : x.slice(5))) ?? []
  return {
    grid: { left: 8, right: 12, top: 40, bottom: 4, containLabel: true },
    legend: { top: 0, left: 0, type: 'scroll' },
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'line', lineStyle: { color: '#8A93A3', width: 1 } },
      formatter: (ps: any) => {
        const rows = (ps as any[]).filter((p) => p.value > 0)
        const total = rows.reduce((a, p) => a + p.value, 0)
        const head = d?.granularity === 'week' ? `${d.dates[ps[0].dataIndex]} 起始周（仅统计所选范围内日期）` : d?.dates[ps[0].dataIndex]
        return `<div style="font-weight:600;margin-bottom:4px">${head}</div>` +
          rows.reverse().map((p) => `<div style="display:flex;gap:12px;justify-content:space-between">${p.marker}${p.seriesName}<b style="font-weight:500">${formatVolume(p.value)}</b></div>`).join('') +
          `<div style="border-top:1px solid #E6E8EC;margin-top:4px;padding-top:4px;display:flex;justify-content:space-between"><span>合计</span><b>${formatVolume(total)}</b></div>`
      },
    },
    xAxis: { type: 'category', data: labels, boundaryGap: false },
    yAxis: { type: 'value', axisLabel: { formatter: (v: number) => formatVolume(v) } },
    series: series.value.map((s) => ({
      name: s.name, type: 'line', stack: 'total', data: s.values, symbol: 'none', smooth: 0.2,
      lineStyle: { width: 1.5, color: s.color }, itemStyle: { color: s.color }, areaStyle: { color: s.color, opacity: 0.18 },
      emphasis: { focus: 'series' },
    })),
  }
})
</script>

<template>
  <ChartCard title="声量趋势" :subtitle="data?.granularity === 'week' ? '按周 · 按病原堆叠' : '按日 · 按病原堆叠'" :source="m?.source" :note="m?.note"
    :loading="loading" :has-data="!!data" :error="error" :empty="!!data && empty" @retry="reload">
    <p class="trend-note">统计范围跟随顶部时间框：不超过 120 天按日统计，超过 120 天按周汇总。</p>
    <EChart :option="option" height="260px" />
  </ChartCard>
</template>

<style scoped>
.trend-note { margin: 0 0 6px; color: var(--ink-3); font-size: 12px; line-height: 1.6; }
</style>
