<script setup lang="ts">
import type { EChartsOption } from 'echarts'
import { ElConfigProvider, ElDatePicker, ElOption, ElOptionGroup, ElSelect } from 'element-plus'
import zhCn from 'element-plus/es/locale/lang/zh-cn'
import { computed, onMounted, onScopeDispose, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { getVolumeWarnings } from '@/api/endpoints'
import type { VolumeAlertLevel } from '@/api/types'
import EChart from '@/components/charts/EChart.vue'
import Sparkline from '@/components/charts/Sparkline.vue'
import ChartCard from '@/components/common/ChartCard.vue'
import SourceBadge from '@/components/common/SourceBadge.vue'
import { useAsync } from '@/composables/useAsync'
import { useFiltersStore } from '@/stores/filters'
import { useMetaStore } from '@/stores/meta'
import { formatVolume } from '@/utils/format'

const filters = useFiltersStore()
const meta = useMetaStore()
const route = useRoute()
const routeParam = (key: string) => {
  const value = route.query[key]
  return typeof value === 'string' ? value : ''
}
const linkedKeyword = routeParam('keyword')
const country = ref(linkedKeyword ? routeParam('country') : filters.country ?? '')
const province = ref(linkedKeyword && country.value === 'CHN' ? routeParam('province') : '')
const start = ref(linkedKeyword ? routeParam('start') : filters.start)
const end = ref(linkedKeyword ? routeParam('end') : filters.end)
const queryKeyword = ref(linkedKeyword || '流感')
watch(country, () => { province.value = '' })
const validation = ref('')
const applied = ref<{ country?: string; province?: string; start?: string; end?: string; keyword?: string; pathogens?: string }>({
  country: country.value || undefined, keyword: queryKeyword.value,
  ...(province.value ? { province: province.value } : {}),
  ...(start.value && end.value ? { start: start.value, end: end.value } : {}),
  ...(linkedKeyword && routeParam('pathogens') ? { pathogens: routeParam('pathogens') } : {}),
})
const keyword = ref('')
const checkedAt = ref('')
const params = () => applied.value
const req = useAsync(async () => {
  const result = await getVolumeWarnings(params())
  checkedAt.value = new Date().toLocaleTimeString('zh-CN', { hour12: false })
  return result
}, params, { datasets: ['daily_count'] })
watch(() => req.data.value, (data) => {
  if (!data) return
  if (!start.value) start.value = data.query_start ?? filters.start
  if (!end.value) end.value = data.query_end ?? filters.end
})
const range = computed({
  get: () => start.value && end.value ? [start.value, end.value] as [string, string] : null,
  set: (value: [string, string] | null) => {
    start.value = value?.[0] ?? ''
    end.value = value?.[1] ?? ''
  },
})
function submit() {
  if (!start.value || !end.value || start.value > end.value) {
    validation.value = '请选择有效时间范围，开始日期不能晚于结束日期。'
    return
  }
  if (queryKeyword.value && !keywordOptions.value.some((entry) => entry.keyword === queryKeyword.value)) {
    validation.value = '请选择固定中文词典中的病原或症状。'
    return
  }
  validation.value = ''
  const next = { country: country.value || undefined, start: start.value, end: end.value, keyword: queryKeyword.value.trim() || undefined,
    ...(province.value ? { province: province.value } : {}) }
  if (JSON.stringify(next) === JSON.stringify(applied.value)) void req.reload()
  else applied.value = next
}
let timer: ReturnType<typeof setInterval> | undefined
onMounted(() => {
  timer = setInterval(() => { if (!document.hidden && !req.loading.value) void req.reload() }, 60_000)
})
onScopeDispose(() => clearInterval(timer))

const labels: Record<VolumeAlertLevel, string> = { normal: '正常', watch: '关注', alert: '预警', insufficient: '数据不足' }
const rank: Record<VolumeAlertLevel, number> = { alert: 3, watch: 2, normal: 1, insufficient: 0 }
const models: Record<string, string> = { seasonal_naive: '周周期基线', exponential_smoothing: '指数平滑' }
const items = computed(() => [...(req.data.value?.items ?? [])].sort((left, right) =>
  Number(left.stale) - Number(right.stale) || rank[right.level] - rank[left.level] || (right.current ?? 0) - (left.current ?? 0)))
watch(items, (rows) => {
  if (!rows.some((row) => row.keyword === keyword.value)) keyword.value = rows[0]?.keyword ?? ''
}, { immediate: true })
const selected = computed(() => items.value.find((item) => item.keyword === keyword.value))
const keywordOptions = computed(() => req.data.value?.keyword_dictionary ?? [])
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
const observations = computed(() => selected.value?.history.filter((point) => point.value != null) ?? [])
const historicalAlerts = computed(() => selected.value?.history.filter((point) => point.level === 'alert' || point.level === 'watch') ?? [])
const forecast = computed(() => selected.value?.forecast ?? [])
const forecastAlerts = computed(() => forecast.value.filter((point) => point.level === 'alert'))
const forecastWatches = computed(() => forecast.value.filter((point) => point.level === 'watch'))
const forecastLevel = computed<VolumeAlertLevel>(() => {
  if (!forecast.value.length) return 'insufficient'
  return forecast.value.reduce<VolumeAlertLevel>((level, point) => rank[point.level ?? 'insufficient'] > rank[level] ? point.level! : level, 'insufficient')
})
const forecastPeak = computed(() => forecast.value.reduce<typeof forecast.value[number] | null>((peak, point) => !peak || point.value > peak.value ? point : peak, null))
const forecastPeriod = computed(() => forecast.value.length ? `${forecast.value[0]!.date} — ${forecast.value[forecast.value.length - 1]!.date}` : '暂无可用预测区间')
const historicalPeriod = computed(() => req.data.value ? `${req.data.value.query_start ?? '—'} — ${req.data.value.query_end ?? '—'}` : '正在读取声量数据')
const historySpark = computed(() => observations.value.map((point) => point.value!))
const forecastSpark = computed(() => forecast.value.map((point) => point.value))
const forecastPeakWeek = computed(() => forecast.value.reduce<typeof forecast.value[number] | null>((peak, point) => point.weekly_value == null ? peak : !peak || point.weekly_value > peak.weekly_value! ? point : peak, null))
const statusTitle = computed(() => !forecast.value.length ? '暂无预测' : forecastLevel.value === 'insufficient' ? '数据不足' : labels[forecastLevel.value])
const statusCaption = computed(() => forecastLevel.value === 'watch' ? '声量偏高，未继续上升' : forecastLevel.value === 'normal' ? '未来7天无预警' : !forecast.value.length ? '选择其他时间范围' : '周声量基线不足')
const peakThresholdRatio = computed(() => {
  const peak = forecastPeakWeek.value?.weekly_value
  const threshold = selected.value?.forecast_threshold
  return peak != null && threshold != null && threshold > 0 ? peak / threshold : null
})
const peakThresholdText = computed(() => peakThresholdRatio.value == null ? '暂无阈值对比' : peakThresholdRatio.value > 1 ? `高于阈值 ${((peakThresholdRatio.value - 1) * 100).toFixed(1)}%` : `低于阈值 ${((1 - peakThresholdRatio.value) * 100).toFixed(1)}%`)
const comparisonScale = computed(() => Math.max(forecastPeakWeek.value?.weekly_value ?? 0, selected.value?.forecast_threshold ?? 0, 1) * 1.15)
const rounded = (value: number | null | undefined) => value == null ? '—' : Math.round(value).toLocaleString('zh-CN')
const growthLabel = (value: number | null | undefined, change?: number | null) => value == null ? change != null && change > 0 ? '由0上升' : '—' : `${value > 0 ? '+' : ''}${(value * 100).toFixed(1)}%`
const amount = (value: number | null | undefined) => value == null ? '—' : formatVolume(value)
const exact = (value: number | null | undefined) => value == null ? '—' : value.toLocaleString('zh-CN', { maximumFractionDigits: 3 })
const warningTitle = computed(() => {
  const date = forecastAlerts.value.map((point) => point.date).sort()[0]
  if (!date || !selected.value) return ''
  const [year, month, day] = date.split('-')
  return `预警｜${countryLabel.value} · ${selected.value.keyword}｜${year}年${Number(month)}月${Number(day)}日`
})
const option = computed((): EChartsOption => {
  const item = selected.value
  if (!item) return {}
  const history = new Map(item.history.map((point) => [point.date, point]))
  const predictions = new Map(item.forecast.map((point) => [point.date, point]))
  const dates = [...new Set([...history.keys(), ...predictions.keys()])].sort()
  const lastObservation = [...item.history].reverse().find((point) => point.value != null && !point.partial)
  const firstPrediction = item.forecast[0]
  return {
    animation: false,
    grid: { left: 52, right: 22, top: 42, bottom: 62 },
    legend: { left: 'center', top: 0, itemWidth: 12, itemHeight: 3, itemGap: 18,
      data: ['历史声量', '预测声量', '预警阈值'] },
    tooltip: { trigger: 'axis', confine: true, formatter: (parameters: any) => {
      const day = parameters[0]?.axisValue as string
      const observation = history.get(day)
      const prediction = predictions.get(day)
      return [day, observation?.value != null ? `当日声量：${exact(observation.value)} 条` : '',
        (prediction ? item.forecast_threshold : observation?.alert_threshold) != null ? `预警阈值：${exact(prediction ? item.forecast_threshold : observation?.alert_threshold)} 条` : '',
        observation?.weekly_value != null ? `7日声量：${exact(observation.weekly_value)} 条` : '',
        observation?.previous_week_value != null ? `前7日声量：${exact(observation.previous_week_value)} 条` : '',
        observation?.level ? `历史状态：${labels[observation.level]}` : '',
        prediction ? `预测当日声量：${exact(prediction.value)} 条` : '',
        prediction?.weekly_value != null ? `预测7日声量：${exact(prediction.weekly_value)} 条` : '',
        prediction?.previous_week_value != null ? `前7日声量：${exact(prediction.previous_week_value)} 条` : '',
        prediction ? `周环比：${growthLabel(prediction.weekly_growth, prediction.weekly_change)}` : '',
        prediction?.level ? `预测风险：${labels[prediction.level]}` : '',
        prediction?.lower != null ? `经验误差带：${exact(prediction.lower)}–${exact(prediction.upper)} 条` : ''].filter(Boolean).join('<br>')
    } },
    xAxis: { type: 'category', data: dates, boundaryGap: false, axisLabel: { formatter: (value: string) => value.slice(5), hideOverlap: true } },
    yAxis: { type: 'value', name: '7日声量 / 条', min: 0 },
    dataZoom: [{ type: 'inside' }, { type: 'slider', height: 16, bottom: 6, borderColor: '#EEF0F3', fillerColor: 'rgba(43,58,140,.06)', handleSize: '70%' }],
    series: [
      { name: '历史声量', type: 'line', showSymbol: false, symbolSize: 4, lineStyle: { width: 2 }, itemStyle: { color: '#2B3A8C' },
        markArea: firstPrediction ? { silent: true, itemStyle: { color: 'rgba(43,58,140,.035)' }, label: { show: false },
          data: [[{ xAxis: firstPrediction.date }, { xAxis: item.forecast[item.forecast.length - 1]!.date }]] } : undefined,
        markLine: firstPrediction ? { silent: true, symbol: 'none', label: { show: false }, lineStyle: { color: '#B9C0CE', type: 'dashed' }, data: [{ xAxis: firstPrediction.date }] } : undefined,
        data: dates.map((day) => { const point = history.get(day); return point && !point.partial ? point.weekly_value ?? null : null }) },
      { name: '预测声量', type: 'line', symbolSize: 4, lineStyle: { width: 2, type: 'dashed', color: '#E58E26' }, itemStyle: { color: '#E58E26' },
        data: dates.map((day) => predictions.get(day)?.weekly_value ?? (firstPrediction && day === lastObservation?.date ? lastObservation.weekly_value ?? null : null)) },
      { name: '预警阈值', type: 'line', symbol: 'none', lineStyle: { width: 2, type: 'dashed', color: '#E5484D' }, itemStyle: { color: '#E5484D' },
        data: dates.map((day) => predictions.has(day) ? item.forecast_threshold : history.get(day)?.alert_threshold ?? null) },
      ...(['历史声量', '预测声量'] as const).map((name) => ({
        name, type: 'effectScatter' as const, coordinateSystem: 'cartesian2d' as const,
        animation: true, showEffectOn: 'render' as const, symbolSize: 8, z: 6,
        rippleEffect: { period: 2.5, scale: 3, brushType: 'stroke' as const, number: 3 },
        itemStyle: { color: '#E5484D', borderColor: '#FFF', borderWidth: 1 },
        tooltip: { show: false },
        data: (name === '历史声量' ? item.history : item.forecast)
          .filter((point) => point.level === 'alert' && point.weekly_value != null && !('partial' in point && point.partial))
          .map((point) => [dates.indexOf(point.date), point.weekly_value!]),
      })),
    ],
  }
})
</script>

<template>
  <div class="volume-warning">
    <ElConfigProvider :locale="zhCn">
      <form class="query-bar" aria-label="声量预测查询" @submit.prevent="submit">
        <label class="query-field"><span>国家/地区</span>
          <ElSelect v-model="country" filterable clearable placeholder="全球" aria-label="国家" data-testid="warning-country" class="country-select" @change="submit">
            <ElOption label="全球" value="" />
            <ElOption v-for="item in countries" :key="item.iso3" :label="item.name_zh" :value="item.iso3" />
          </ElSelect>
        </label>
        <label class="query-field"><span>时间</span>
          <ElDatePicker v-model="range" type="daterange" value-format="YYYY-MM-DD" format="YYYY/MM/DD" range-separator="至"
            start-placeholder="开始日期" end-placeholder="结束日期" :clearable="false" aria-label="查询时间范围" data-testid="warning-range" class="range-select" @change="submit" />
        </label>
        <label class="query-field"><span>keyword</span>
          <ElSelect v-model="queryKeyword" filterable clearable placeholder="全部中文关键词" aria-label="查询keyword"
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
      <div class="context-bar">
        <div><strong>{{ countryLabel }}</strong><span class="context-divider">/</span><span>{{ historicalPeriod }}</span><span v-if="selected" class="context-keyword">{{ selected.keyword }}</span></div>
        <span class="refresh-status"><i :class="{ loading: req.loading.value }"></i>{{ req.loading.value ? '正在更新' : `最近检查 ${checkedAt || '—'}` }} · 每60秒检查</span>
      </div>

      <div class="kpi-row" :aria-busy="req.loading.value">
        <article class="kpi-card" :class="{ dim: req.loading.value }">
          <div class="kl">区间声量 <SourceBadge v-if="req.meta.value" :source="req.meta.value.source" /></div>
          <div class="kv num">{{ observations.length ? amount(observations.reduce((total, point) => total + point.value!, 0)) : '—' }}<small>条</small></div>
          <div class="kd">{{ observations.length }}个有记录日 · {{ selected?.keyword ?? '尚未选择关键词' }}</div>
          <Sparkline v-if="historySpark.length" class="spark" :values="historySpark" color="#2B3A8C" />
        </article>
        <article class="kpi-card" :class="{ dim: req.loading.value }">
          <div class="kl">历史异常天数</div>
          <div class="kv num" :class="{ watch: historicalAlerts.length }">{{ selected ? historicalAlerts.length : '—' }}<small>天</small></div>
          <div class="kd">{{ historicalAlerts.filter(point => point.level === 'alert').length }}天预警 · {{ historicalAlerts.filter(point => point.level === 'watch').length }}天关注</div>
        </article>
        <article class="kpi-card" :class="{ dim: req.loading.value }">
          <div class="kl">未来7天预测总量</div>
          <div class="kv num">{{ forecast.length ? amount(forecast.reduce((total, point) => total + point.value, 0)) : '—' }}<small>条</small></div>
          <div class="kd">{{ forecastPeak ? `单日峰值 ${amount(forecastPeak.value)} 条` : '暂无预测' }}</div>
          <Sparkline v-if="forecastSpark.length" class="spark" :values="forecastSpark" color="#E58E26" />
        </article>
        <article class="kpi-card warning-card" :class="[forecastLevel, { dim: req.loading.value, 'has-warning': warningTitle }]">
          <div v-if="warningTitle" class="warning-card-content warning-pulse" role="alert" :aria-label="warningTitle">
            <div class="status-card-heading"><span class="warning-icon" aria-hidden="true">!</span><strong>预警</strong></div>
            <h2>{{ countryLabel }} · {{ selected?.keyword }}</h2>
            <p>{{ warningTitle.split('｜').at(-1) }}</p>
          </div>
          <div v-else class="status-card-content">
            <div class="status-card-heading"><span class="state-icon" aria-hidden="true">{{ forecastLevel === 'normal' ? '✓' : forecastLevel === 'watch' ? '!' : '—' }}</span><strong class="risk-value">{{ statusTitle }}</strong></div>
            <p>{{ statusCaption }}</p>
          </div>
        </article>
      </div>


      <div class="main-row">
        <ChartCard class="trend-card" title="声量走势与预测" :source="req.meta.value?.source"
          :loading="req.loading.value" :has-data="!!req.data.value" :error="req.error.value" :empty="!selected" empty-text="当前国家、时间与关键词下暂无声量记录">
          <template #actions>
            <ElSelect v-if="items.length > 1" v-model="keyword" filterable aria-label="预测keyword" data-testid="display-keyword" class="display-keyword">
              <ElOption v-for="item in items" :key="item.keyword" :label="item.keyword" :value="item.keyword" />
            </ElSelect>
          </template>
          <template v-if="selected">
            <div class="chart-context selection"><strong>{{ selected.keyword }}</strong></div>
            <EChart :option="option" height="350px" />
            <div class="chart-foot"><span>历史 {{ historicalPeriod }}</span><span>预测 {{ forecastPeriod }}</span></div>
            <p v-if="!forecast.length" class="inline-note">区间末尾需有至少14个连续完整观测日才能预测；缺失日期不按零处理。</p>
          </template>
        </ChartCard>

        <ChartCard class="summary-card" title="预测概览" :loading="req.loading.value" :has-data="!!req.data.value" :error="req.error.value" :empty="!selected">
          <template v-if="selected">
            <div class="forecast-period">{{ forecast.length ? forecastPeriod : '暂无预测区间' }}</div>
            <template v-if="forecastPeakWeek">
              <div class="peak-block">
                <span class="metric-label">预测7日声量峰值</span>
                <div class="peak-value num">{{ rounded(forecastPeakWeek.weekly_value) }}<small>条</small></div>
                <span class="peak-date">{{ forecastPeakWeek.date }}</span>
              </div>
              <div v-if="selected.forecast_threshold != null" class="threshold-comparison" :class="forecastLevel">
                <div class="comparison-heading"><span>峰值与阈值</span><strong>{{ peakThresholdText }}</strong></div>
                <div class="comparison-track" role="img" :aria-label="`预测7日峰值${rounded(forecastPeakWeek.weekly_value)}条，阈值${rounded(selected.forecast_threshold)}条`">
                  <span class="comparison-fill" :style="{ width: `${Math.min((forecastPeakWeek.weekly_value ?? 0) / comparisonScale * 100, 100)}%` }"></span>
                  <span v-if="(forecastPeakWeek.weekly_value ?? 0) > selected.forecast_threshold" class="comparison-excess" :style="{ left: `${selected.forecast_threshold / comparisonScale * 100}%`, width: `${((forecastPeakWeek.weekly_value ?? 0) - selected.forecast_threshold) / comparisonScale * 100}%` }"></span>
                  <span class="threshold-marker" :style="{ left: `${selected.forecast_threshold / comparisonScale * 100}%` }"></span>
                </div>
                <div class="comparison-legend"><span>预测峰值</span><span :title="exact(selected.forecast_threshold)">阈值 {{ rounded(selected.forecast_threshold) }} 条</span></div>
              </div>
              <dl class="forecast-facts">
                <div><dt>对应前7日</dt><dd class="num">{{ rounded(forecastPeakWeek.previous_week_value) }} 条</dd></div>
                <div><dt>峰值周环比</dt><dd class="num">{{ growthLabel(forecastPeakWeek.weekly_growth, forecastPeakWeek.weekly_change) }}</dd></div>
                <div v-if="forecastAlerts.length" class="first-alert"><dt>首次预警</dt><dd>{{ forecastAlerts[0]?.date }}</dd></div>
                <div v-else-if="forecastWatches.length" class="first-watch"><dt>首次关注</dt><dd>{{ forecastWatches[0]?.date }}</dd></div>
              </dl>
            </template>
            <div v-else class="forecast-empty">{{ statusTitle }}</div>
          </template>
        </ChartCard>
      </div>

      <div class="bottom-row">
        <ChartCard class="method-card" title="预测方法与评估" :subtitle="selected?.model ? models[selected.model] : '暂无可用模型'"
          :loading="req.loading.value" :has-data="!!req.data.value" :error="req.error.value" :empty="!selected">
          <div v-if="selected" class="method-content">
            <div>
              <h4>预测方法</h4>
              <p>周周期基线与指数平滑通过逐日滚动回测选模，生成后续7天预测，汇总为7日声量。</p>
              <dl class="method-facts">
                <div><dt>当前模型</dt><dd>{{ selected.model ? models[selected.model] : '暂无可用模型' }}</dd></div>
                <div><dt>历史周均声量</dt><dd>{{ exact(selected.baseline) }} 条</dd></div>
                <div><dt>预警阈值</dt><dd>{{ exact(selected.forecast_threshold) }} 条/7日</dd></div>
              </dl>
              <h4>阈值计算</h4>
              <p>排除本期与对比期，取此前4–8个完整周的声量均值＋3倍样本标准差，标准差下限为1条。历史阈值逐日更新，预测区间固定起点阈值。</p>
              <h4>状态判断</h4>
              <p>最近7天与此前7天对比：未超阈值为正常；超阈值且未上升为关注；超阈值且上升为预警。</p>
            </div>
            <div>
              <h4>滚动回测</h4>
              <div v-if="selected.backtest.some(point => point.samples > 0)" class="table-scroll">
                <table><thead><tr><th>提前</th><th>样本</th><th>MAE / 条</th><th>WAPE</th></tr></thead>
                  <tbody><tr v-for="point in selected.backtest" :key="point.horizon"><td>{{ point.horizon }}天</td><td>{{ point.samples }}</td><td>{{ point.mae == null ? '—' : point.mae.toFixed(1) }}</td><td>{{ point.wape == null ? '—' : `${(point.wape * 100).toFixed(1)}%` }}</td></tr></tbody>
                </table>
              </div>
              <p v-else>暂无回测结果。</p>
              <p>MAE为平均绝对误差，WAPE为加权绝对百分比误差，数值越小，回测误差越小。</p>
            </div>
          </div>
        </ChartCard>
        <ChartCard title="历史异常记录" :subtitle="`${historicalAlerts.length}个异常日`" :loading="req.loading.value" :has-data="!!req.data.value" :error="req.error.value" :empty="!selected">
          <template v-if="selected">
            <div v-if="historicalAlerts.length" class="history-events">
              <div v-for="point in [...historicalAlerts].reverse().slice(0, 6)" :key="point.date" class="history-event">
                <i :class="point.level"></i><div><div class="event-date"><span class="num">{{ point.date }}</span><span class="status-text" :class="point.level">{{ labels[point.level!] }}</span></div><p>7日声量 <strong class="num">{{ rounded(point.weekly_value) }}</strong> 条 <span>· 阈值 {{ rounded(point.alert_threshold) }} 条</span></p></div>
              </div>
            </div>
            <div v-else class="quiet-state"><span class="quiet-symbol">—</span><strong>暂无历史异常记录</strong></div>
          </template>
        </ChartCard>
      </div>

    </div>
  </div>
</template>

<style scoped>
.volume-warning { min-width: 0; }
.warning-card { display: flex; align-items: center; }
.warning-card.normal { background: #F2F8F4; border-color: #DCECE2; }
.warning-card.watch { background: #FFFAEE; border-color: #F1E2BD; }
.warning-card.has-warning { border-color: #F1B5BA; border-left: 4px solid #D92D3B; background: #FFF0F1; color: #B42330; }
.warning-card-content, .status-card-content { min-width: 0; width: 100%; }
.status-card-heading { display: flex; align-items: center; gap: 9px; }
.status-card-heading strong { font-size: 20px; line-height: 1.4; font-weight: 600; margin: 0; }
.warning-card.normal .status-card-heading { color: #397957; }
.warning-card.watch .status-card-heading { color: #A36B0A; }
.warning-card-content h2 { margin: 7px 0 3px; font-size: 16px; font-weight: 600; line-height: 1.5; overflow-wrap: anywhere; }
.warning-card-content p, .status-card-content p { margin: 6px 0 0; font-size: 11px; color: var(--ink-2); }
.state-icon, .warning-icon { display: inline-flex; align-items: center; justify-content: center; flex: 0 0 24px; height: 24px; border-radius: 50%; background: rgba(127, 140, 130, .1); font-size: 16px; font-weight: 700; }
.warning-icon { background: #D92D3B; color: #FFF; }
.warning-card-content p { color: #B42330; font-weight: 500; }
.warning-pulse { animation: warning-text-pulse 2s ease-in-out infinite; }
.warning-pulse p { color: inherit; }
@keyframes warning-text-pulse {
  0%, 100% { color: #B42330; text-shadow: none; }
  50% { color: #F0142F; text-shadow: 0 0 6px rgba(240, 20, 47, .45), 0 0 14px rgba(240, 20, 47, .25); }
}
@media (prefers-reduced-motion: reduce) {
  .warning-pulse { animation: none; }
}
.forecast-period { color: var(--ink-3); font-size: 11px; line-height: 1.7; }
.peak-block { padding: 24px 0 22px; }
.metric-label { color: var(--ink-2); font-size: 12px; }
.peak-value { margin: 9px 0 5px; font-size: 36px; font-weight: 500; color: var(--primary); line-height: 1.2; letter-spacing: -1px; overflow-wrap: anywhere; }
.peak-value small { font-size: 12px; font-weight: 400; margin-left: 6px; color: var(--ink-3); }
.peak-date { font-size: 11px; color: var(--ink-3); }
.threshold-comparison { padding: 16px 0 20px; border-top: 1px solid var(--line-soft); border-bottom: 1px solid var(--line-soft); }
.comparison-heading { display: flex; justify-content: space-between; gap: 8px; font-size: 11px; color: var(--ink-2); }
.comparison-heading strong { font-weight: 500; color: #397957; }
.threshold-comparison.alert .comparison-heading strong { color: #C7373D; }
.threshold-comparison.watch .comparison-heading strong { color: #A36B0A; }
.comparison-track { position: relative; height: 9px; border-radius: 5px; background: var(--track); margin: 18px 0 12px; }
.comparison-fill, .comparison-excess { position: absolute; left: 0; top: 0; height: 100%; border-radius: 5px; background: #6075AD; }
.comparison-excess { background: #E5484D; border-radius: 0 5px 5px 0; }
.threshold-marker { position: absolute; top: -5px; width: 2px; height: 19px; background: #E5484D; }
.comparison-legend { display: flex; justify-content: space-between; gap: 8px; font-size: 10px; color: var(--ink-3); }
.forecast-facts { margin: 10px 0 0; }
.forecast-facts > div { display: flex; justify-content: space-between; gap: 12px; padding: 12px 0; border-bottom: 1px solid var(--line-soft); font-size: 12px; }
.forecast-facts .first-alert dd { color: #C7373D; font-weight: 600; }
.forecast-facts .first-watch dd { color: #A36B0A; }
.forecast-empty { padding: 70px 0; text-align: center; color: var(--ink-3); }
.query-bar { display: flex; align-items: center; flex-wrap: wrap; gap: 10px 18px; padding: 10px 20px; border-bottom: 1px solid var(--line-soft); }
.query-field { display: flex; align-items: center; gap: 8px; min-width: 0; }
.query-field > span { color: var(--ink-3); font-size: 12px; white-space: nowrap; }
.country-select { width: 170px; }
.keyword-select { width: 210px; }
.range-select { width: 270px !important; flex: none; }
.workspace { display: flex; flex-direction: column; gap: var(--gap); padding: 12px 20px 24px; }
.context-bar, .context-bar > div { display: flex; align-items: center; gap: 10px; }
.context-bar { justify-content: space-between; min-height: 22px; color: var(--ink-2); font-size: 11px; flex-wrap: wrap; }
.context-bar strong { color: var(--ink); font-size: 12px; font-weight: 500; }
.context-divider { color: #CBD0D9; }
.context-keyword { padding: 1px 7px; border-radius: 4px; background: var(--track); color: var(--primary); }
.refresh-status { display: flex; align-items: center; gap: 6px; color: var(--ink-3); }
.refresh-status i { width: 5px; height: 5px; border-radius: 50%; background: #8A93A3; }
.refresh-status i.loading { background: var(--primary); }
.error-notice { display: flex; justify-content: space-between; gap: 12px; padding: 9px 12px; border: 1px solid #F4D1D2; border-radius: 6px; color: var(--alert); background: #FFF8F8; font-size: 12px; }
.error-notice button { border: 0; color: inherit; background: none; cursor: pointer; }
.kpi-row { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: var(--gap); }
.kpi-card { position: relative; border: 1px solid var(--line); border-radius: var(--radius); padding: 12px 14px; min-height: 98px; transition: opacity .15s; }
.kpi-card.dim { opacity: .6; }
.kl { display: flex; align-items: center; gap: 6px; font-size: 12px; color: var(--ink-2); }
.kv { font-size: 30px; font-weight: 300; letter-spacing: -.5px; margin-top: 4px; line-height: 1.2; }
.kv small { font-size: 12px; font-weight: 400; color: var(--ink-3); margin-left: 4px; }
.kd { font-size: 11px; color: var(--ink-2); margin-top: 5px; max-width: calc(100% - 62px); }
.kpi-card:nth-child(2) .kd, .kpi-card:last-child .kd { max-width: 100%; }
.spark { position: absolute; right: 14px; bottom: 14px; }
.risk-value { display: flex; align-items: center; gap: 9px; font-size: 24px; line-height: 36px; }
.main-row { display: grid; grid-template-columns: minmax(0, 1fr) 300px; gap: var(--gap); align-items: stretch; }
.chart-context { display: flex; align-items: center; justify-content: space-between; gap: 10px; font-size: 11px; color: var(--ink-3); margin-bottom: 12px; }
.chart-context strong { color: var(--ink); font-weight: 500; font-size: 12px; }
.phase-label { display: flex; align-items: center; gap: 5px; }
.phase-label i { width: 9px; height: 9px; background: #F1F3F8; border: 1px solid #E6E8EF; border-radius: 2px; }
.display-keyword { width: 130px; }
.chart-foot { display: flex; justify-content: space-between; gap: 10px; border-top: 1px solid var(--line-soft); padding-top: 10px; color: var(--ink-3); font-size: 11px; flex-wrap: wrap; }
.inline-note { margin: 8px 0 0; color: var(--mock-fg); font-size: 11px; }
.summary-card :deep(.card-b) { padding-top: 18px; }
.method-facts > div { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 9px 0; border-bottom: 1px solid var(--line-soft); font-size: 11px; }
dt { color: var(--ink-3); }
dd { margin: 0; color: var(--ink); }
.status-pill { display: inline-flex; align-items: center; gap: 5px; border-radius: 4px; padding: 2px 7px; font-size: 11px; white-space: nowrap; background: var(--track); color: var(--ink-2); }
.status-pill i { width: 4px; height: 4px; background: currentColor; border-radius: 50%; }
.status-pill.watch { background: #FFF4DB; color: #9C6C16; }
.status-pill.alert { background: #FDEDEE; color: #C7373D; }
.status-pill.normal { background: #EEF3F0; color: #4C6A57; }
.watch { color: #9C6C16; }
.alert { color: var(--alert); }
.insufficient { color: var(--ink-3); }
.normal { color: var(--ink); }
.status-text { font-size: 11px; }
.bottom-row { display: grid; grid-template-columns: minmax(0, 1fr) 300px; gap: var(--gap); }
.table-scroll { overflow-x: auto; }
table { width: 100%; border-collapse: collapse; font-size: 12px; }
th { color: var(--ink-3); font-size: 11px; font-weight: 400; background: #FAFBFC; }
th, td { text-align: left; padding: 9px 10px; border-bottom: 1px solid var(--line-soft); white-space: nowrap; }
tbody tr:last-child td { border-bottom: 0; }
tbody tr:hover { background: #FAFBFC; }
.numeric { text-align: right; }
.muted { color: var(--ink-3); }
.history-events { max-height: 338px; overflow-y: auto; }
.history-event { display: flex; align-items: baseline; gap: 10px; padding: 11px 0; border-bottom: 1px solid var(--line-soft); }
.history-event > i { flex-shrink: 0; width: 5px; height: 5px; background: currentColor; border-radius: 50%; }
.history-event > div { flex: 1; min-width: 0; }
.event-date { display: flex; justify-content: space-between; gap: 8px; font-size: 12px; }
.history-event p { margin: 4px 0 0; font-size: 11px; color: var(--ink-2); }
.history-event p strong { color: var(--ink); font-weight: 500; }
.history-event p span { color: var(--ink-3); }
.quiet-state { display: flex; flex-direction: column; align-items: center; justify-content: center; flex: 1; min-height: 180px; padding: 20px; text-align: center; }
.quiet-symbol { color: #CBD0D9; font-size: 28px; }
.quiet-state strong { font-size: 12px; font-weight: 400; color: var(--ink-2); }
.quiet-state p { font-size: 11px; color: var(--ink-3); line-height: 1.8; }
.method-content { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 24px; }
.method-content > div { min-width: 0; }
.method-content h4 { font-weight: 500; margin: 0 0 8px; font-size: 12px; }
.method-content p { color: var(--ink-2); font-size: 11px; line-height: 1.9; }
.method-facts { margin: 0 0 16px; }
@media (max-width: 1200px) { .main-row, .bottom-row { grid-template-columns: minmax(0, 1fr) 280px; } }
@media (max-width: 960px) { .kpi-row { grid-template-columns: repeat(2, minmax(0, 1fr)); } .main-row, .bottom-row { grid-template-columns: minmax(0, 1fr); } .method-content { grid-template-columns: 1fr; gap: 0; } }
@media (max-width: 600px) { .query-bar { padding: 10px 12px; gap: 10px; } .workspace { padding: 12px; } .query-field { width: 100%; justify-content: space-between; } .query-field > :deep(.el-select) { width: 270px; max-width: calc(100% - 75px); } .range-select { max-width: calc(100% - 75px); } .refresh-status, .phase-label { display: none; } .chart-foot { flex-direction: column; } .kpi-row { gap: 8px; } .kpi-card { padding: 10px; } .spark { display: none; } .kd { max-width: 100%; } }
</style>
