<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { getCountryVolume } from '@/api/endpoints'
import EChart from '@/components/charts/EChart.vue'
import ChartCard from '@/components/common/ChartCard.vue'
import { countryPie, countrySlices, countryTrend } from './coverageCharts'
import { useAsync } from '@/composables/useAsync'

const selected = ref<string | null>(null)
const { data, loading, error } = useAsync(signal => getCountryVolume({}, signal), [],
  { datasets: ['daily_count'] })
watch(data, value => {
  if (!value) return
  selected.value = null
})
const slices = computed(() => data.value ? countrySlices(data.value) : [])
const pie = computed(() => data.value ? countryPie(data.value, selected.value) : {})
const trend = computed(() => data.value ? countryTrend(data.value, selected.value) : {})
const subtitle = computed(() => selected.value ? slices.value.find(c => c.key === selected.value)?.name : '声量前三国家')
function choose(event: unknown) {
  const key = (event as { data?: { key?: string } }).data?.key
  if (key && slices.value.some(c => c.key === key)) selected.value = selected.value === key ? null : key
}
</script>

<template>
  <section class="country-volume" aria-label="国家声量分析" :aria-busy="loading">
    <header class="section-header">
      <h3>国家声量分析</h3>
      <span class="period">{{ data ? `${data.start} ～ ${data.end}` : '最新 120 天' }}</span>
    </header>
    <div class="charts-row" :style="{ display: 'grid', gridTemplateColumns: 'minmax(0, 1fr) minmax(0, 1fr)', gap: 'var(--gap, 12px)' }">
      <ChartCard title="国家声量占比" subtitle="前五国家与其他" source="real" :loading="loading" :error="error"
        :empty="!!data && !slices.length" empty-text="暂无声量数据">
        <div v-if="data" class="chart" role="img" aria-label="国家声量占比饼图，点击国家查看趋势">
          <EChart :option="pie" height="300px" @click="choose" />
        </div>
      </ChartCard>
      <ChartCard title="国家声量趋势" :subtitle="subtitle" source="real" :loading="loading" :error="error"
        :empty="!!data && !slices.length" empty-text="暂无声量数据">
        <template #actions><el-button v-if="selected" size="small" text @click="selected = null">恢复对比</el-button></template>
        <div v-if="data" class="chart" role="img" aria-label="国家每日声量对比曲线图"><EChart :option="trend" height="300px" /></div>
      </ChartCard>
    </div>
  </section>
</template>

<style scoped>
.country-volume { display: flex; flex-direction: column; gap: 12px; }
.section-header { display: flex; align-items: center; justify-content: space-between; gap: 16px; }
h3 { margin: 0; color: var(--ink); font-size: 14px; font-weight: 600; }
.period { color: var(--ink-3); font-size: 12px; }
.charts-row { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--gap); }
.charts-row > :deep(.card) { min-height: 350px; }
.chart { width: 100%; min-width: 0; }
</style>
