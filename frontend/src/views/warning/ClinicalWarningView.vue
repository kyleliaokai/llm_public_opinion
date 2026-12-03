<script setup lang="ts">
import type { EChartsOption } from 'echarts'
import { computed, ref, watch } from 'vue'
import { getWarnings } from '@/api/endpoints'
import type { WarningRecord } from '@/api/types'
import EChart from '@/components/charts/EChart.vue'
import Sparkline from '@/components/charts/Sparkline.vue'
import ChartCard from '@/components/common/ChartCard.vue'
import { useAsync } from '@/composables/useAsync'
import { INK, INK_2, STATUS } from '@/theme/chart'
import { inWarningWindow, warningAccuracy, warningWindow, type WarningRange } from '@/utils/warningAccuracy'
import { warningTrend } from '@/utils/warningTrend'

const selected = ref('')
const showAll = ref(false)
const range = ref<WarningRange>('52')
const horizon = ref(1)
const params = () => ({ range: range.value })
const req = useAsync(() => getWarnings(params()), () => params())
const TYPE_NAME: Record<string, string> = { clinical: '阳性率预测', clinical_opinion: '舆情+阳性率预测' }
const LEVEL_COLOR: Record<string, string> = { 常态: STATUS.normal, 关注: STATUS.watch, 预警: STATUS.alert }

const rows = computed(() => req.data.value ?? [])
const window = computed(() => warningWindow(rows.value, range.value))
const groupKey = (row: WarningRecord) => JSON.stringify([
  row.region_code, row.source_dataset, row.model_version, row.rule_version, row.rate_unit,
])
const forecastKey = (row: WarningRecord) => JSON.stringify([groupKey(row), row.forecast_type])
const groups = computed(() => {
  const entries = new Map<string, WarningRecord[]>()
  for (const row of rows.value.filter((item) => item.record_type === 'forecast' && inWarningWindow(item.forecast_origin_date, window.value))) {
    const key = forecastKey(row)
    entries.set(key, [...(entries.get(key) ?? []), row])
  }
  return [...entries].map(([key, records]) => {
    const origin = records.map((row) => row.forecast_origin_date ?? '').sort().at(-1) ?? ''
    const forecasts = records.filter((row) => (row.forecast_origin_date ?? '') === origin)
      .sort((left, right) => (left.horizon ?? Number.MAX_SAFE_INTEGER) - (right.horizon ?? Number.MAX_SAFE_INTEGER)
        || (left.start_date ?? '').localeCompare(right.start_date ?? '') || left.id - right.id)
    const row = forecasts[0]!
    return { key, origin, forecasts, row, name: `${row.region_name ?? row.region_code ?? '未标注地区'} · ${row.source_dataset ?? '未标注数据集'} · ${TYPE_NAME[row.forecast_type ?? ''] ?? row.forecast_type ?? '未标注类型'}` }
  }).sort((left, right) => right.origin.localeCompare(left.origin))
})
const active = computed(() => groups.value.find((item) => item.key === selected.value) ?? groups.value[0])
watch(groups, (items) => {
  if (!items.some((item) => item.key === selected.value)) selected.value = items[0]?.key ?? ''
})
const subject = computed(() => active.value?.row ?? rows.value.find((row) => row.record_type === 'history' && inWarningWindow(row.end_date, window.value)))
const grouped = computed(() => subject.value ? rows.value.filter((row) => groupKey(row) === groupKey(subject.value!)) : [])
const selectedOrigin = computed(() => active.value?.origin ?? '')
const forecasts = computed(() => active.value?.forecasts ?? [])
const trend = computed(() => warningTrend(grouped.value, forecasts.value, window.value, horizon.value,
  subject.value?.forecast_type ?? null))
const firstForecast = computed(() => forecasts.value[0])
const unit = computed(() => subject.value?.rate_unit === 'proportion_0_to_1' ? '%' : subject.value?.rate_unit ?? '原始值（单位未注明）')
const valueOf = (value: number | null) => value === null ? null : value * (subject.value?.rate_unit === 'proportion_0_to_1' ? 100 : 1)
const formatRate = (value: number | null | undefined, row = subject.value) => value == null ? '—'
  : `${(value * (row?.rate_unit === 'proportion_0_to_1' ? 100 : 1)).toFixed(2)}${row?.rate_unit === 'proportion_0_to_1' ? '%' : ''}`
const weekOf = (row: WarningRecord) => row.year != null && row.week != null
  ? `${row.year}-W${String(row.week).padStart(2, '0')}` : row.start_date?.slice(0, 10) ?? `记录 ${row.id}`
const levelLabel = (level: string | null | undefined) => level === '常态' ? '正常' : level
const colorOf = (row: WarningRecord | undefined) => LEVEL_COLOR[row?.level_name ?? ''] ?? INK_2
const hasChartValues = computed(() => trend.value.some((point) =>
  point.actual !== null || point.historical !== null || point.forecast !== null || point.threshold !== null))
const listed = computed(() => showAll.value ? groups.value : groups.value.slice(0, 8))
const counts = computed(() => ({
  alarm: groups.value.filter((item) => item.row.is_alarm === 1).length,
  watch: groups.value.filter((item) => item.row.level_name === '关注').length,
  upcoming: groups.value.filter((item) => item.forecasts.some((row) => row.is_alarm === 1)).length,
}))
const forecastValues = (records: WarningRecord[]) => records.map((row) => row.predicted_rate).filter((value): value is number => value !== null)
const barMax = computed(() => Math.max(...forecasts.value.flatMap((row) => [row.predicted_rate ?? 0, row.threshold_rate ?? 0]), 0.000001) * 1.4)
const barW = (value: number | null) => `${Math.max(0, Math.min(100, ((value ?? 0) / barMax.value) * 100))}%`
const accuracy = computed(() => warningAccuracy(rows.value, subject.value, window.value))
const hasAccuracy = computed(() => accuracy.value.points.some((point) => point.samples > 0))
const formatError = (value: number | null) => value === null ? '—' : `${value.toFixed(1)}%`
const accuracyOption = computed<EChartsOption>(() => ({
  grid: { left: 8, right: 8, top: 12, bottom: 4, containLabel: true },
  tooltip: { trigger: 'axis', valueFormatter: (value: any) => value == null ? '—' : `${Number(value).toFixed(1)}%` },
  xAxis: { type: 'category', data: ['提前 1 周', '提前 2 周', '提前 3 周', '提前 4 周'] },
  yAxis: { type: 'value', axisLabel: { formatter: (value: number) => `${value}%` } },
  series: [{ type: 'bar', barWidth: 26, data: accuracy.value.points.map((point) => point.mape === null ? null : Number(point.mape.toFixed(1))),
    itemStyle: { color: '#2B3A8C', borderRadius: [4, 4, 0, 0] },
    label: { show: true, position: 'top', color: INK, formatter: (point: any) => point.value == null ? '—' : `${point.value}%` } }],
}))

const mainOption = computed<EChartsOption>(() => {
  const points = trend.value
  const labels = points.map((point) => point.label)
  const historicalName = `历史预测（提前 ${horizon.value} 周）`
  const latestName = '最新批次预测（1～4周）'
  return {
    grid: { left: 8, right: 16, top: 36, bottom: 8, containLabel: true },
    legend: { top: 0, left: 0, data: ['历史实际值', historicalName, latestName, '阈值'] },
    tooltip: { trigger: 'axis', valueFormatter: (value: any) => value == null ? '—' : `${Number(value).toFixed(2)}${unit.value === '%' ? '%' : ''}` },
    xAxis: { type: 'category', data: labels, boundaryGap: false, axisLabel: { interval: Math.max(0, Math.ceil(labels.length / 9) - 1) } },
    yAxis: { type: 'value', name: unit.value, axisLabel: { formatter: (value: number) => `${value}${unit.value === '%' ? '%' : ''}` } },
    series: [
      { name: '历史实际值', type: 'line', symbol: 'none', connectNulls: false, lineStyle: { color: INK, width: 2 }, itemStyle: { color: INK },
        data: points.map((point) => valueOf(point.actual)) },
      { name: historicalName, type: 'line', symbol: 'circle', symbolSize: 4, connectNulls: false,
        lineStyle: { color: '#2B3A8C', width: 2, type: 'dashed' }, itemStyle: { color: '#2B3A8C' },
        data: points.map((point) => valueOf(point.historical)) },
      { name: latestName, type: 'line', symbol: 'diamond', symbolSize: 7, connectNulls: false,
        lineStyle: { color: '#9EA8D2', width: 2, type: 'dotted' }, itemStyle: { color: '#9EA8D2' },
        data: points.map((point) => valueOf(point.forecast)) },
      { name: '阈值', type: 'line', symbol: 'none', connectNulls: false, lineStyle: { color: STATUS.alert, type: 'dashed', width: 1 }, itemStyle: { color: STATUS.alert },
        data: points.map((point) => valueOf(point.threshold)) },
    ],
  }
})
</script>

<template>
  <div class="page">
    <header class="page-h">
      <div>
        <h1>南方流感预警预测</h1>
        <p>舆情和阳性率监测与预测预警<span v-if="window.start && window.end"> · {{ window.start }} 至 {{ window.end }}</span></p>
      </div>
      <div class="legend-h">
        <span v-for="(color, name) in LEVEL_COLOR" :key="name"><i :style="{ background: color }"></i>{{ name }}</span>
        <em>等级和阈值均以源表为准</em>
      </div>
    </header>

    <div class="grid-top">
      <ChartCard title="监测与预测" :source="req.meta.value?.source"
        :loading="req.loading.value" :error="req.error.value" :empty="!!req.data.value && !hasChartValues"
        empty-text="当前数据组暂无可展示的历史或预测值" @retry="req.reload()">
        <template #actions>
          <div class="seg" role="group" aria-label="预警时间范围">
            <button v-for="item in [{ key: '26', label: '近半年' }, { key: '52', label: '近一年' }, { key: 'all', label: '全部' }]"
              :key="item.key" :class="{ on: range === item.key }" :aria-pressed="range === item.key"
              @click="range = item.key as WarningRange">{{ item.label }}</button>
          </div>
          <div class="seg" role="group" aria-label="历史预测提前周数">
            <button v-for="weeks in [1, 2, 3, 4]" :key="weeks" :class="{ on: horizon === weeks }"
              :aria-pressed="horizon === weeks" @click="horizon = weeks">提前 {{ weeks }} 周</button>
          </div>
        </template>
        <EChart :option="mainOption" height="340px" />
      </ChartCard>

      <section class="now">
        <div class="now-h"><span>本批次首周等级</span><em class="num">{{ firstForecast ? weekOf(firstForecast) : '—' }}</em></div>
        <template v-if="firstForecast && !req.loading.value && !req.error.value">
          <div class="level" :style="{ color: colorOf(firstForecast) }"><i :style="{ background: colorOf(firstForecast) }"></i>{{ levelLabel(firstForecast.level_name) ?? '未提供等级' }}</div>
          <div class="now-v num">{{ formatRate(firstForecast.predicted_rate) }}<small>预测值</small></div>
          <div class="now-sub num">源表阈值 {{ formatRate(firstForecast.threshold_rate) }}</div>
          <h4>本批次预测结果</h4>
          <ol class="fc">
            <li v-for="row in forecasts" :key="row.id">
              <span class="w num">{{ weekOf(row) }}<small>提前 {{ row.horizon ?? '—' }} 周</small></span>
              <span class="bar"><b :style="{ width: barW(row.predicted_rate), background: colorOf(row) }"></b><u v-if="row.threshold_rate !== null" :style="{ left: barW(row.threshold_rate) }"></u></span>
              <span class="v num">{{ formatRate(row.predicted_rate) }}</span>
              <span class="chip" :style="{ color: colorOf(row), borderColor: colorOf(row) }">{{ levelLabel(row.level_name) ?? '未提供' }}</span>
            </li>
          </ol>
        </template>
        <p v-else class="now-sub">{{ req.loading.value ? '加载中…' : req.error.value ? '加载失败，请重试' : '暂无预测记录，不判定风险等级' }}</p>
        <dl class="ver">
          <div><dt>预测模型</dt><dd :title="subject?.model_version ?? ''">{{ TYPE_NAME[subject?.forecast_type ?? ''] ?? '—' }}</dd></div>
          <div><dt>预测起点</dt><dd class="num">{{ selectedOrigin.slice(0, 10) || '—' }}</dd></div>
          <div><dt>预警数据截至</dt><dd>{{ req.meta.value?.as_of ?? '—' }}</dd></div>
        </dl>
      </section>
    </div>

    <div class="grid-bottom">
      <ChartCard title="预测准确度" :source="req.meta.value?.source" :loading="req.loading.value"
        :empty="!!req.data.value && !hasAccuracy"
        :empty-text="subject?.region_code === 'South' ? '所选范围内暂无可共同配对的南方预测与非零真实值' : '当前仅评估南方预测'"
        :error="req.error.value" @retry="req.reload()">
        <div class="gain" v-if="hasAccuracy">
          <b class="num">{{ formatError(accuracy.points[0]!.mape) }}</b>
          <span>提前 1 周预测阳性率的平均误差；提前 4 周为 {{ formatError(accuracy.points[3]!.mape) }}</span>
        </div>
        <EChart :option="accuracyOption" height="210px" />
      </ChartCard>

      <ChartCard title="预测预警清单" :source="req.meta.value?.source" :loading="req.loading.value"
        :error="req.error.value" :empty="!!req.data.value && !groups.length" @retry="req.reload()">
        <div class="sum">
          <span><b class="num" style="color: var(--alert)">{{ counts.alarm }}</b> 组首周预警</span>
          <span><b class="num" style="color: #B07D00">{{ counts.watch }}</b> 组首周关注</span>
          <span><b class="num">{{ counts.upcoming }}</b> 组批次内有预警</span>
        </div>
        <table class="wl">
          <thead><tr><th>预测对象</th><th>预测走势</th><th class="r">首周预测</th><th class="r">预测起点</th><th class="r">阈值</th><th>首周等级</th><th>预警标记</th></tr></thead>
          <tbody>
            <tr v-for="item in listed" :key="item.key" :class="{ on: active?.key === item.key }" @click="selected = item.key">
              <td :title="`${item.row.model_version ?? ''} · ${item.row.rule_version ?? ''}`"><i class="dot" :style="{ background: colorOf(item.row) }"></i>{{ item.name }}</td>
              <td><Sparkline :values="forecastValues(item.forecasts)" :color="colorOf(item.row)" :width="80" :height="22" /></td>
              <td class="r num">{{ formatRate(item.row.predicted_rate, item.row) }}</td>
              <td class="r num">{{ item.origin.slice(0, 10) || '—' }}</td>
              <td class="r num">{{ formatRate(item.row.threshold_rate, item.row) }}</td>
              <td><span class="chip" :style="{ color: colorOf(item.row), borderColor: colorOf(item.row) }">{{ levelLabel(item.row.level_name) ?? '未提供' }}</span></td>
              <td>{{ item.row.is_alarm === 1 ? '是' : item.row.is_alarm === 0 ? '否' : '未提供' }}</td>
            </tr>
          </tbody>
        </table>
        <button v-if="groups.length > 8" class="more" @click="showAll = !showAll">{{ showAll ? '收起' : `展开全部 ${groups.length} 组预测` }}</button>
      </ChartCard>
    </div>
  </div>
</template>

<style scoped>
.page { padding: 18px 20px 28px; display: flex; flex-direction: column; gap: var(--gap); min-width: 1280px; }
.page-h { display: flex; align-items: flex-end; justify-content: space-between; gap: 16px; margin-bottom: 4px; }
.page-h h1 { margin: 0; font-size: 20px; font-weight: 600; letter-spacing: .3px; }
.page-h p { margin: 4px 0 0; color: var(--ink-2); font-size: 12.5px; }
.legend-h { display: flex; align-items: center; gap: 14px; font-size: 12px; color: var(--ink-2); }
.legend-h span { display: flex; align-items: center; gap: 5px; }
.legend-h i { width: 10px; height: 10px; border-radius: 2px; }
.legend-h em { font-style: normal; color: var(--ink-3); }
.grid-top { display: grid; grid-template-columns: minmax(0, 1fr) 330px; gap: var(--gap); }
.grid-bottom { display: grid; grid-template-columns: 1fr 1.25fr; gap: var(--gap); }
.seg { display: flex; border: 1px solid var(--line); border-radius: 6px; overflow: hidden; }
.seg button { border: none; background: var(--bg); padding: 3px 10px; font-size: 12px; color: var(--ink-2); cursor: pointer; }
.seg button.on { background: var(--ink); color: #fff; }

.now { border: 1px solid var(--line); border-radius: var(--radius); padding: 14px 16px; display: flex; flex-direction: column; }
.now-h { display: flex; justify-content: space-between; font-size: 12px; color: var(--ink-2); }
.now-h em { font-style: normal; color: var(--ink-3); }
.level { display: flex; align-items: center; gap: 8px; font-size: 28px; font-weight: 600; margin: 10px 0 2px; }
.level i { width: 12px; height: 12px; border-radius: 50%; }
.now-v { font-size: 30px; font-weight: 300; letter-spacing: -.5px; }
.now-v small { font-size: 12px; color: var(--ink-3); margin-left: 6px; font-weight: 400; }
.now-sub { font-size: 12px; color: var(--ink-3); }
.now h4 { margin: 18px 0 8px; font-size: 12.5px; font-weight: 600; }
.fc { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 9px; }
.fc li { display: grid; grid-template-columns: 74px 1fr 50px 40px; gap: 8px; align-items: center; font-size: 12px; }
.fc .w { color: var(--ink-2); display: flex; flex-direction: column; line-height: 1.2; }
.fc .w small { font-size: 10.5px; color: var(--ink-3); }
.fc .bar { position: relative; height: 6px; background: var(--track); border-radius: 3px; }
.fc .bar b { position: absolute; left: 0; top: 0; bottom: 0; border-radius: 3px; }
.fc .bar u { position: absolute; top: -3px; bottom: -3px; width: 1px; background: var(--alert); }
.fc .v { text-align: right; }
.chip { font-size: 11px; border: 1px solid; border-radius: 4px; text-align: center; line-height: 16px; padding: 0 5px; display: inline-block; }
.ver { margin: auto 0 0; padding-top: 16px; display: flex; flex-direction: column; gap: 6px; border-top: 1px solid var(--line-soft); }
.ver div { display: flex; justify-content: space-between; gap: 10px; font-size: 11.5px; }
.ver dt { color: var(--ink-3); }
.ver dd { margin: 0; color: var(--ink-2); text-align: right; }

.gain { display: flex; align-items: baseline; gap: 10px; margin-bottom: 4px; }
.gain b { font-size: 30px; font-weight: 300; color: var(--primary); }
.gain span { font-size: 12px; color: var(--ink-2); }
.sum { display: flex; gap: 22px; font-size: 12px; color: var(--ink-2); margin-bottom: 6px; }
.sum b { font-size: 18px; font-weight: 500; margin-right: 2px; }
.wl { width: 100%; border-collapse: collapse; font-size: 12.5px; }
.wl th { text-align: left; font-weight: 500; color: var(--ink-3); font-size: 11.5px; padding: 6px 6px; border-bottom: 1px solid var(--line); }
.wl td { padding: 5px 6px; border-bottom: 1px solid var(--line-soft); }
.wl .r { text-align: right; }
.wl tbody tr { cursor: pointer; }
.wl tbody tr:hover, .wl tbody tr.on { background: var(--track); }
.wl .dot { display: inline-block; width: 8px; height: 8px; border-radius: 2px; margin-right: 6px; }
.wl .up { color: var(--alert); }
.more { margin-top: 8px; border: none; background: none; color: var(--ink-2); font-size: 12px; cursor: pointer; padding: 4px 0; }
.more:hover { color: var(--ink); }
</style>
