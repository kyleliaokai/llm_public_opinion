<script setup lang="ts">
import type { EChartsOption } from 'echarts'
import { ElConfigProvider, ElOption, ElOptionGroup, ElSelect } from 'element-plus'
import zhCn from 'element-plus/es/locale/lang/zh-cn'
import { computed, onMounted, onScopeDispose, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { getVolumeWarningKeywordCoverage, getVolumeWarnings } from '@/api/endpoints'
import type { VolumeAlertLevel, VolumeKeyword } from '@/api/types'
import EChart from '@/components/charts/EChart.vue'
import ChartCard from '@/components/common/ChartCard.vue'
import { useAsync } from '@/composables/useAsync'
import { useMetaStore } from '@/stores/meta'
import { expandHistory } from './history'
import FilteredWarningCarousel from './FilteredWarningCarousel.vue'
import { HISTORY_COLOR } from './warningPalette'
import { dateAxis } from './dateAxis'

const meta = useMetaStore()
const root = ref<HTMLElement>()
const availableHeight = ref('calc(100dvh - 98px)')
let layoutObserver: ResizeObserver | undefined
function fitViewport() {
  if (root.value) availableHeight.value = `${Math.max(0, window.innerHeight - root.value.getBoundingClientRect().top - window.scrollY)}px`
}
onMounted(() => {
  fitViewport()
  window.addEventListener('resize', fitViewport)
  const shell = root.value?.closest('.shell')
  if (shell && typeof ResizeObserver !== 'undefined') {
    layoutObserver = new ResizeObserver(fitViewport)
    layoutObserver.observe(shell)
  }
})
onScopeDispose(() => { window.removeEventListener('resize', fitViewport); layoutObserver?.disconnect() })
const route = useRoute()
const routeParam = (key: string) => {
  const value = route.query[key]
  return typeof value === 'string' ? value : ''
}
const linkedKeyword = routeParam('keyword')
const country = ref(linkedKeyword ? routeParam('country') : 'CHN')
const province = ref(linkedKeyword && country.value === 'CHN' ? routeParam('province') : '')
const queryKeyword = ref(linkedKeyword || '流感')
watch(country, () => { province.value = '' })
const validation = ref('')
const applied = ref<{ country?: string; province?: string; keyword?: string; pathogens?: string }>({
  country: country.value || undefined, keyword: queryKeyword.value,
  ...(province.value ? { province: province.value } : {}),
  ...(linkedKeyword && routeParam('pathogens') ? { pathogens: routeParam('pathogens') } : {}),
})
const scopeParams = computed(() => ({ country: country.value || undefined,
  province: country.value === 'CHN' ? province.value || undefined : undefined }))
const keywordCoverage = useAsync(signal => getVolumeWarningKeywordCoverage(scopeParams.value, signal),
  () => JSON.stringify(scopeParams.value))
const MIN_KEYWORD_RECORD_DAYS = 600
const keyword = ref('')
const params = () => applied.value
const req = useAsync((signal) => getVolumeWarnings({ ...params(), history_mode: 'observed' }, signal), params, { datasets: ['daily_count'] })
function submit() {
  if (queryKeyword.value && !keywordOptions.value.some((entry) => entry.keyword === queryKeyword.value)) {
    validation.value = '请选择固定中文词典中的病原或症状。'
    return
  }
  validation.value = ''
  const next = { country: country.value || undefined, keyword: queryKeyword.value.trim() || undefined,
    ...(province.value ? { province: province.value } : {}) }
  if (JSON.stringify(next) === JSON.stringify(applied.value)) void req.reload()
  else applied.value = next
}
function changeCountry() {
  province.value = ''
  validation.value = ''
  applied.value = { country: country.value || undefined, keyword: queryKeyword.value || undefined }
}

const rank: Record<VolumeAlertLevel, number> = { alert: 2, normal: 1, insufficient: 0 }
const items = computed(() => [...(req.data.value?.items ?? [])].sort((left, right) =>
  Number(left.stale) - Number(right.stale) || rank[right.level] - rank[left.level] || (right.current ?? 0) - (left.current ?? 0))
  .filter(item => keywordOptions.value.some(option => option.keyword === item.keyword)))
watch(items, (rows) => {
  if (!rows.some((row) => row.keyword === keyword.value)) keyword.value = rows[0]?.keyword ?? ''
}, { immediate: true })
const selected = computed(() => {
  const item = items.value.find((item) => item.keyword === keyword.value)
  const data = req.data.value
  if (!item || data?.history_mode !== 'observed' || !data.query_start || !data.query_end || !data.history_today) return item
  return expandHistory(item, data.query_start, data.query_end, data.history_today)
})
const keywordDictionary = ref<VolumeKeyword[]>([])
watch(() => req.data.value?.keyword_dictionary, dictionary => {
  if (dictionary) keywordDictionary.value = dictionary
}, { immediate: true })
const keywordOptions = computed(() => {
  const covered = new Set((keywordCoverage.data.value?.items ?? [])
    .filter(item => item.recorded_days >= MIN_KEYWORD_RECORD_DAYS).map(item => item.keyword))
  return keywordDictionary.value.filter(entry => covered.has(entry.keyword))
})
watch([keywordOptions, () => keywordCoverage.loading.value], ([options, loading]) => {
  if (loading || !keywordCoverage.data.value || !keywordDictionary.value.length || !queryKeyword.value
      || options.some(entry => entry.keyword === queryKeyword.value)) return
  queryKeyword.value = options[0]?.keyword ?? ''
  if (queryKeyword.value) submit()
}, { immediate: true })
const keywordGroups = computed(() => [
  { label: '病原', entries: keywordOptions.value.filter((entry) => entry.category === 'pathogen') },
  { label: '症状', entries: keywordOptions.value.filter((entry) => entry.category === 'symptom') },
])
const countries = computed(() => [...meta.countries].sort((left, right) => right.volume - left.volume))
const countryLabel = computed(() => {
  const iso = req.data.value ? req.data.value.country : applied.value.country
  const place = iso ? meta.countryByIso(iso)?.name_zh ?? iso : '全球'
  const provinceCode = req.data.value ? req.data.value.province : applied.value.province
  const provinceName = provinceCode ? meta.provinceByCode(provinceCode)?.name_zh ?? provinceCode : ''
  return provinceName ? `${place} · ${provinceName}` : place
})
const forecast = computed(() => selected.value?.forecast ?? [])
const chartForecast = computed(() => [...(selected.value?.forecast_history ?? []), ...forecast.value])
const historicalEnd = computed(() => [...(selected.value?.history ?? [])].reverse().find(point => point.value != null && !point.partial)?.date)
const forecastPeriod = computed(() => chartForecast.value.length ? `${chartForecast.value[0]!.date} — ${chartForecast.value.at(-1)!.date}` : '暂无可用预测区间')
const historicalPeriod = computed(() => req.data.value ? `${req.data.value.query_start ?? '—'} — ${req.data.value.query_end ?? '—'}` : '正在读取声量数据')
const exact = (value: number | null | undefined) => value == null ? '—' : value.toLocaleString('zh-CN', { maximumFractionDigits: 3 })
const carouselItems = computed(() => items.value)
const scopeKey = computed(() => JSON.stringify(applied.value))
const chartRange = ref<'recent' | 'all'>('recent')
const chartZoom = ref<Partial<Record<'volume' | 'warning', { start: number; end: number }>>>({})
watch([chartRange, selected], () => { chartZoom.value = {} })
function updateZoom(chart: 'volume' | 'warning', event: unknown) {
  const payload = event as { start?: number; end?: number; batch?: { start?: number; end?: number }[] }
  const zoom = payload.batch?.[0] ?? payload
  if (zoom.start != null && zoom.end != null) chartZoom.value = { ...chartZoom.value, [chart]: { start: zoom.start, end: zoom.end } }
}
function recentRange(dates: string[], first?: string, chart?: 'volume' | 'warning') {
  const zoom = chart && chartZoom.value[chart]
  if (zoom && dates.length) {
    return { startValue: dates[Math.round((dates.length - 1) * zoom.start / 100)], endValue: dates[Math.round((dates.length - 1) * zoom.end / 100)] }
  }
  return { startValue: [dates[chartRange.value === 'recent' ? Math.max(0, dates.length - 30) : 0]!, first ?? dates[0]!].sort().at(-1), endValue: dates.at(-1) }
}
const option = computed((): EChartsOption => {
  const item = selected.value
  if (!item) return {}
  const history = new Map((item.history ?? []).map((point) => [point.date, point]))
  const predictions = new Map(chartForecast.value.map((point) => [point.date, point]))
  const dates = [...new Set([...history.keys(), ...predictions.keys()])].sort()
  const firstPrediction = item.forecast[0]
  const visibleRange = recentRange(dates, undefined, 'volume')
  return {
    animation: false,
    grid: { left: 52, right: 22, top: 30, bottom: 65 },
    legend: { left: 'center', top: 0, itemWidth: 12, itemHeight: 3, itemGap: 18,
      data: ['历史声量', '预测声量'] },
    tooltip: { trigger: 'axis', confine: true, formatter: (parameters: any) => {
      const day = parameters[0]?.axisValue as string
      const observation = history.get(day)
      const prediction = predictions.get(day)
      return [day,
        observation?.value != null && !observation.partial ? `历史声量：${exact(observation.value)} 条` : '',
        prediction?.value != null ? `预测声量：${exact(prediction.value)} 条` : '',
      ].filter(Boolean).join('<br>')
    } },
    xAxis: dateAxis(dates, visibleRange.startValue, visibleRange.endValue, historicalEnd.value),
    yAxis: { type: 'value', name: '声量 / 条', min: 0 },
    dataZoom: [{ type: 'inside', ...visibleRange }, { type: 'slider', ...visibleRange, height: 14, bottom: 6, borderColor: '#EEF0F3', fillerColor: 'rgba(43,58,140,.09)', handleSize: '70%' }],
    series: [
      { name: '历史声量', type: 'line', showSymbol: false, symbolSize: 4, lineStyle: { width: 2.5 }, itemStyle: { color: HISTORY_COLOR },
        areaStyle: { color: 'rgba(13,148,148,.055)' },
        markArea: firstPrediction ? { silent: true, itemStyle: { color: 'rgba(43,58,140,.035)' }, label: { show: false },
          data: [[{ xAxis: firstPrediction.date }, { xAxis: item.forecast[item.forecast.length - 1]!.date }]] } : undefined,
        markLine: firstPrediction ? { silent: true, symbol: 'none', label: { show: false }, lineStyle: { color: '#B9C0CE', type: 'dashed' }, data: [{ xAxis: firstPrediction.date }] } : undefined,
        data: dates.map((day) => { const point = history.get(day); return point && !point.partial ? point.value ?? null : null }) },
      { name: '预测声量', type: 'line', showSymbol: false, symbolSize: 4, lineStyle: { width: 2, type: 'dashed', color: '#E58E26' }, itemStyle: { color: '#E58E26' },
        data: dates.map((day) => predictions.get(day)?.value ?? null) },
    ],
  }
})

const validGrade = (point: { warning_grade?: number | null; partial?: boolean }) =>
  !point.partial && point.warning_grade != null && Number.isInteger(point.warning_grade) && point.warning_grade >= 1 && point.warning_grade <= 5
const warningCoverage = computed(() => ({
  history: selected.value?.history?.filter(validGrade).length ?? 0,
  forecast: chartForecast.value.filter(validGrade).length,
}))
const warningOption = computed((): EChartsOption => {
  const item = selected.value
  if (!item) return {}
  const history = new Map((item.history ?? []).map((point) => [point.date, point]))
  const predictions = new Map(chartForecast.value.map((point) => [point.date, point]))
  const dates = [...new Set([...history.keys(), ...predictions.keys()])].sort()
  const gradeAt = (day: string) => {
    const point = predictions.get(day) ?? history.get(day)
    return point && validGrade(point) ? point.warning_grade! : null
  }
  const firstGradedDay = dates.find((day) => gradeAt(day) != null)
  const visibleRange = recentRange(dates, firstGradedDay, 'warning')
  return {
    animation: false,
    grid: { left: 52, right: 22, top: 32, bottom: 65 },
    legend: { left: 'center', top: 0, itemWidth: 12, itemHeight: 3, itemGap: 18,
      data: ['历史等级', '预测等级'] },
    tooltip: { trigger: 'axis', confine: true, formatter: (parameters: any) => {
      const day = parameters[0]?.axisValue as string
      const grade = gradeAt(day)
      const observation = history.get(day)
      const prediction = predictions.get(day)
      return [day,
        observation && validGrade(observation) ? `历史等级：${observation.warning_grade}级` : '',
        prediction && validGrade(prediction) ? `预测等级：${prediction.warning_grade}级` : '',
        grade == null ? '数据不足' : '',
        observation?.warning_observed_days != null && observation.warning_observed_days < 7
          ? `按${observation.warning_observed_days}个观测日的日均声量折算7日量分级` : '',
      ].filter(Boolean).join('<br>')
    } },
    xAxis: dateAxis(dates, visibleRange.startValue, visibleRange.endValue, historicalEnd.value),
    yAxis: { type: 'value', name: '预警等级', nameGap: 10, min: 0, max: 6, interval: 1,
      axisLabel: { formatter: (value: number) => value >= 1 && value <= 5 ? `${value}级` : '' }, splitLine: { show: false } },
    dataZoom: [{ type: 'inside', ...visibleRange }, { type: 'slider', ...visibleRange, height: 16, bottom: 6, borderColor: '#EEF0F3', fillerColor: 'rgba(43,58,140,.06)', handleSize: '70%' }],
    series: [
      { name: '历史等级', type: 'line', animation: false, symbol: 'circle', symbolSize: 4, showAllSymbol: true, z: 4,
        lineStyle: { width: 2, color: HISTORY_COLOR }, itemStyle: { color: HISTORY_COLOR },
        data: dates.map(day => { const point = history.get(day); return point && validGrade(point) ? point.warning_grade! : null }),
        markArea: item.forecast.length ? { silent: true, itemStyle: { color: 'rgba(43,58,140,.035)' },
          label: { show: false }, data: [[{ xAxis: item.forecast[0]!.date }, { xAxis: item.forecast[item.forecast.length - 1]!.date }]] } : undefined,
      },
      { name: '预测等级', type: 'line', animation: false, symbol: 'circle', symbolSize: 5, z: 5,
        lineStyle: { width: 2, type: 'dashed', color: '#E58E26' }, itemStyle: { color: '#E58E26' },
        data: dates.map(day => {
          const point = predictions.get(day)
          return point && validGrade(point) ? point.warning_grade! : null
        }),
      },
      { name: '2级及以上预警', type: 'scatter', coordinateSystem: 'cartesian2d',
        animation: false, symbolSize: 8, z: 6, clip: false,
        itemStyle: { color: '#E5484D', borderColor: '#FFF', borderWidth: 1 }, tooltip: { show: false },
        data: dates.flatMap((day, index) => {
          const grades = [history.get(day), predictions.get(day)].flatMap(point => point && validGrade(point) && point.warning_grade! >= 2 ? [point.warning_grade!] : [])
          return [...new Set(grades)].map(grade => [index, grade])
        }),
      },
    ],
  }
})
</script>

<template>
  <div ref="root" class="volume-warning" :style="{ '--available-height': availableHeight }">
    <ElConfigProvider :locale="zhCn">
      <form class="query-bar" aria-label="声量预测查询" @submit.prevent="submit">
        <label class="query-field"><span>国家/地区</span>
          <ElSelect v-model="country" filterable clearable placeholder="全球" aria-label="国家" data-testid="warning-country" class="country-select" @change="changeCountry">
            <ElOption label="全球" value="" />
            <ElOption v-for="item in countries" :key="item.iso3" :label="item.name_zh" :value="item.iso3" />
          </ElSelect>
        </label>
        <label class="query-field"><span>病原 / 症状</span>
          <ElSelect v-model="queryKeyword" filterable clearable :disabled="keywordCoverage.loading.value || !keywordCoverage.data.value" :loading="keywordCoverage.loading.value" placeholder="仅显示近三年记录≥600天" aria-label="查询keyword"
            data-testid="warning-keyword" class="keyword-select" @change="submit">
            <ElOptionGroup v-for="group in keywordGroups" :key="group.label" :label="group.label">
              <ElOption v-for="entry in group.entries" :key="entry.keyword" :label="entry.keyword" :value="entry.keyword" />
            </ElOptionGroup>
          </ElSelect>
        </label>
      </form>
    </ElConfigProvider>
    <div class="workspace">
      <div v-if="validation || req.error.value" class="error-notice" role="alert">
        <span>{{ validation || `${req.data.value ? '更新失败，保留上次结果：' : '查询失败：'}${req.error.value}` }}</span>
        <button v-if="req.error.value" type="button" @click="req.reload()">重试</button>
      </div>
      <div v-if="req.data.value?.reason && req.data.value.reason !== '所选地区、关键词或日期范围尚无已发布的声量预测结果'" class="error-notice" role="status">{{ req.data.value.reason }}</div>

      <div class="charts-and-alerts">
        <ChartCard class="trend-card" title="声量走势与预测" :source="req.meta.value?.source"
          :loading="req.loading.value" :has-data="!!req.data.value" :error="req.error.value" :empty="!selected" empty-text="当前地区与关键词下暂无声量记录">
          <template #actions>
            <div v-if="selected" class="range-tabs" role="group" aria-label="图表时间范围"><button type="button" :aria-pressed="chartRange === 'recent'" @click="chartRange = 'recent'">近30天</button><button type="button" :aria-pressed="chartRange === 'all'" @click="chartRange = 'all'">全部历史</button></div>
            <ElSelect v-if="items.length > 1" v-model="keyword" filterable aria-label="预测keyword" data-testid="display-keyword" class="display-keyword">
              <ElOption v-for="item in items" :key="item.keyword" :label="item.keyword" :value="item.keyword" />
            </ElSelect>
          </template>
          <template v-if="selected">
            <div class="chart-context selection"><strong>{{ selected.keyword }}</strong></div>
            <EChart :option="option" height="100%" class="dashboard-chart" @datazoom="updateZoom('volume', $event)" />
            <div class="chart-foot"><span>历史 {{ historicalPeriod }}</span><span>预测 {{ forecastPeriod }}</span></div>
            <p v-if="!forecast.length" class="inline-note">预测需至少14个连续已完成日；已发布日无声量记录按0计算。</p>
          </template>
        </ChartCard>

        <ChartCard class="warning-chart-card" title="预警等级走势" subtitle="1级正常 · 2—5级预警"
          :loading="req.loading.value" :has-data="!!req.data.value" :error="req.error.value" :empty="!selected">
          <template #actions><div v-if="selected" class="range-tabs" role="group" aria-label="预警图时间范围"><button type="button" :aria-pressed="chartRange === 'recent'" @click="chartRange = 'recent'">近30天</button><button type="button" :aria-pressed="chartRange === 'all'" @click="chartRange = 'all'">全部历史</button></div></template>
          <template v-if="selected">
            <div class="chart-context"><strong>{{ selected.keyword }}</strong><span class="phase-label"><i></i>阴影为预测区间</span></div>
            <p v-if="!warningCoverage.history && !warningCoverage.forecast" class="inline-note">当前时段暂无可用等级数据</p><EChart :option="warningOption" height="100%" class="dashboard-chart" @datazoom="updateZoom('warning', $event)" />
          </template>
        </ChartCard>
        <FilteredWarningCarousel :items="carouselItems" :country="countryLabel" :keyword="applied.keyword" hide-scope
          :cutoff="req.data.value?.query_end ?? req.data.value?.data_as_of" :scope-key="scopeKey"
          :loading="req.loading.value" :error="req.error.value" />
      </div>

    </div>
  </div>
</template>

<style scoped>
.volume-warning { min-width: 0; display: flex; flex-direction: column; height: var(--available-height); min-height: 0; background: #F6F8FC; }
.query-bar { display: flex; align-items: center; flex-wrap: wrap; gap: 10px 18px; padding: 6px 20px; border-bottom: 1px solid var(--line-soft); flex-shrink: 0; background: white; }
.query-field { display: flex; align-items: center; gap: 8px; min-width: 0; }
.query-field > span { color: var(--ink-3); font-size: 12px; white-space: nowrap; }
.country-select { width: 170px; }
.keyword-select { width: 210px; }
.workspace { display: flex; flex: 1; min-height: 0; flex-direction: column; gap: 8px; padding: 8px 20px; }
.error-notice { display: flex; justify-content: space-between; gap: 12px; padding: 9px 12px; border: 1px solid #F4D1D2; border-radius: 6px; color: var(--alert); background: #FFF8F8; font-size: 12px; }
.error-notice button { border: 0; color: inherit; background: none; cursor: pointer; }
.charts-and-alerts { display: grid; grid-template-columns: minmax(0, 1fr) 300px; grid-template-rows: repeat(2, minmax(0, 1fr)); gap: 10px; flex: 1; min-height: 0; }
.trend-card { grid-area: 1 / 1 / 2 / 2; }
.warning-chart-card { grid-area: 2 / 1 / 3 / 2; }
.charts-and-alerts > .warning-carousel { grid-area: 1 / 2 / 3 / 3; }
.charts-and-alerts > * { min-height: 0; }
.charts-and-alerts :deep(.card-b) { min-height: 0; padding: 5px 12px 8px; }
.charts-and-alerts :deep(.card-h) { padding: 9px 14px 6px; flex-shrink: 0; }
.charts-and-alerts :deep(.card) { border-color: #E4E9F2; box-shadow: 0 2px 7px rgba(34,53,92,.025); }
.dashboard-chart { flex: 1 1 0; min-height: 0; }
.chart-context { display: flex; align-items: center; justify-content: space-between; gap: 10px; font-size: 11px; color: var(--ink-3); margin-bottom: 4px; flex-shrink: 0; }
.chart-context strong { color: var(--ink); font-weight: 500; font-size: 12px; }
.phase-label { display: flex; align-items: center; gap: 5px; }
.phase-label i { width: 9px; height: 9px; background: #F1F3F8; border: 1px solid #E6E8EF; border-radius: 2px; }
.display-keyword { width: 130px; }
.range-tabs { display: inline-flex; border: 1px solid #E6EAF3; border-radius: 5px; padding: 2px; gap: 2px; }
.range-tabs button { border: 0; border-radius: 3px; padding: 2px 8px; font-size: 10px; line-height: 16px; color: var(--ink-3); background: transparent; cursor: pointer; }
.range-tabs button[aria-pressed="true"] { background: #EDF1FA; color: var(--primary); font-weight: 500; }
.range-tabs button:focus-visible { outline: 2px solid var(--primary); outline-offset: 1px; }
.chart-foot { display: flex; justify-content: space-between; gap: 4px 10px; border-top: 1px solid var(--line-soft); padding-top: 5px; color: var(--ink-3); font-size: 11px; flex-wrap: wrap; flex-shrink: 0; }
.inline-note { margin: 8px 0 0; color: var(--mock-fg); font-size: 11px; }
@media (max-width: 1200px) { .charts-and-alerts { grid-template-columns: minmax(0, 1fr) 280px; } }
@media (max-width: 960px) { .volume-warning { height: auto; } .charts-and-alerts { display: flex; flex-direction: column; } .dashboard-chart { flex: none; height: 260px !important; } }
@media (max-width: 600px) { .query-bar { padding: 10px 12px; gap: 10px; } .workspace { padding: 12px; } .query-field { width: 100%; justify-content: space-between; } .query-field > :deep(.el-select) { width: 270px; max-width: calc(100% - 75px); } .phase-label { display: none; } .chart-foot { flex-direction: column; } }
</style>
