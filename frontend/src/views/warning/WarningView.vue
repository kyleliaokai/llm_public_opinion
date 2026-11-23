<script setup lang="ts">
import type { EChartsOption } from 'echarts'
import { computed, ref } from 'vue'
import EChart from '@/components/charts/EChart.vue'
import Sparkline from '@/components/charts/Sparkline.vue'
import ChartCard from '@/components/common/ChartCard.vue'
import { useVolumeStatus } from '@/composables/useVolumeStatus'
import { useFiltersStore } from '@/stores/filters'
import { useMetaStore } from '@/stores/meta'
import { INK, INK_2, OTHER_COLOR, STATUS } from '@/theme/chart'
import { formatPct, formatVolume } from '@/utils/format'
import { addDaysIso, backtest, isoWeek, MODEL_VERSION, statusOf, type LevelName } from '@/utils/volumeForecast'

const filters = useFiltersStore()
const meta = useMetaStore()
const { req, weeks, total, ranked, selected } = useVolumeStatus()

const LEVEL_COLOR: Record<LevelName, string> = { 常态: STATUS.normal, 关注: STATUS.watch, 预警: STATUS.alert }
const range = ref<'26' | '52' | 'all'>('52')

const region = computed(() => {
  if (!filters.country) return '全球'
  const c = meta.countryByIso(filters.country)?.name_zh ?? filters.country
  const p = filters.province ? meta.provinceByCode(filters.province)?.name_zh : null
  return p ? `${c} · ${p}` : c
})
const subject = computed(() => {
  if (!filters.pathogens.length) return '全部病原'
  const names = filters.pathogens.map((c) => meta.pathogenByCode(c)?.name_zh ?? c)
  return names.length > 2 ? `${names.slice(0, 2).join('、')} 等 ${names.length} 种` : names.join('、')
})

const st = computed(() => statusOf(total.value))
const labels = computed(() => weeks.value.map(isoWeek))
const fcLabels = computed(() => {
  const last = weeks.value.at(-1)
  return last ? [1, 2, 3, 4].map((k) => isoWeek(addDaysIso(last, 7 * k))) : []
})
const fcRanges = computed(() => {
  const last = weeks.value.at(-1)
  return last ? [1, 2, 3, 4].map((k) => `${addDaysIso(last, 7 * k).slice(5)} 起`) : []
})

const mainOption = computed<EChartsOption>(() => {
  const n = range.value === 'all' ? total.value.length : Number(range.value)
  const hv = total.value.slice(-n)
  const hl = labels.value.slice(-n)
  const hlv = st.value.history.slice(-n)
  const x = [...hl, ...fcLabels.value]
  if (!hv.length) return {}
  const pad = (arr: (number | null)[], before: number, after: number) => [...Array(Math.max(before, 0)).fill(null), ...arr, ...Array(Math.max(after, 0)).fill(null)]
  const last = hv.at(-1) ?? null
  const bands: any[] = []
  let i = 0
  while (i < hlv.length) {
    let j = i
    while (j + 1 < hlv.length && hlv[j + 1] === hlv[i]) j++
    if (hlv[i] !== '常态') bands.push([{ xAxis: x[i], itemStyle: { color: LEVEL_COLOR[hlv[i]], opacity: 0.13 } }, { xAxis: x[Math.min(j + 1, x.length - 1)] }])
    i = j + 1
  }
  return {
    grid: { left: 8, right: 16, top: 36, bottom: 8, containLabel: true },
    legend: { top: 0, left: 0, data: ['周声量', '预测', '80% 预测区间'] },
    tooltip: { trigger: 'axis', valueFormatter: (v: any) => (v == null ? '—' : `${formatVolume(Number(v))} 条`) },
    xAxis: { type: 'category', data: x, boundaryGap: false, axisLabel: { interval: Math.ceil(x.length / 9) } },
    yAxis: { type: 'value', axisLabel: { formatter: (v: number) => formatVolume(v) } },
    series: [
      {
        name: '周声量', type: 'line', data: pad(hv, 0, 4), symbol: 'none', lineStyle: { color: INK, width: 2 }, itemStyle: { color: INK },
        markArea: { silent: true, data: bands },
        markLine: {
          silent: true, symbol: 'none',
          data: [
            { yAxis: st.value.th.watch, lineStyle: { color: STATUS.watch, type: 'dashed', width: 1 }, label: { formatter: `关注线 ${formatVolume(st.value.th.watch)}`, color: '#B07D00', position: 'insideStartTop' } },
            { yAxis: st.value.th.alert, lineStyle: { color: STATUS.alert, type: 'dashed', width: 1 }, label: { formatter: `预警线 ${formatVolume(st.value.th.alert)}`, color: STATUS.alert, position: 'insideStartTop' } },
          ],
        },
      },
      { name: '80% 预测区间', type: 'line', stack: 'band', data: pad([last, ...st.value.fc.lo], hv.length - 1, 0), symbol: 'none', lineStyle: { opacity: 0 }, itemStyle: { color: '#B9C0D6' }, tooltip: { show: false } },
      {
        name: '80% 预测区间', type: 'line', stack: 'band', symbol: 'none', lineStyle: { opacity: 0 }, itemStyle: { color: '#B9C0D6' }, areaStyle: { color: '#2B3A8C', opacity: 0.1 }, tooltip: { show: false },
        data: pad([0, ...st.value.fc.hi.map((h, k) => h - st.value.fc.lo[k])], hv.length - 1, 0),
      },
      {
        name: '预测', type: 'line', data: pad([last, ...st.value.fc.mean], hv.length - 1, 0), symbol: 'circle', symbolSize: 6,
        lineStyle: { color: '#2B3A8C', width: 2, type: 'dashed' }, itemStyle: { color: '#2B3A8C' },
        markLine: { silent: true, symbol: 'none', lineStyle: { color: '#C3C7CF' }, label: { formatter: '预测起点', color: INK_2 }, data: [{ xAxis: hl.at(-1) }] },
      },
    ],
  }
})

const bt = computed(() => backtest(total.value))
const btOption = computed<EChartsOption>(() => ({
  grid: { left: 8, right: 8, top: 12, bottom: 4, containLabel: true },
  tooltip: { trigger: 'axis', valueFormatter: (v: any) => `${Number(v).toFixed(1)}%` },
  xAxis: { type: 'category', data: ['提前 1 周', '提前 2 周', '提前 3 周', '提前 4 周'] },
  yAxis: { type: 'value', axisLabel: { formatter: (v: number) => `${v}%` } },
  series: [{ type: 'bar', barWidth: 26, data: bt.value.map((e) => Number((e * 100).toFixed(1))), itemStyle: { color: '#2B3A8C', borderRadius: [4, 4, 0, 0] },
    label: { show: true, position: 'top', color: INK, formatter: (p: any) => `${p.value}%` } }],
}))

const counts = computed(() => ({
  预警: selected.value.filter((r) => r.status.level === '预警').length,
  关注: selected.value.filter((r) => r.status.level === '关注').length,
  upcoming: selected.value.filter((r) => r.status.level !== '预警' && r.status.worst === '预警').length,
}))
function focus(code: string) { filters.pathogens = [code] }
const showAll = ref(false)
const listed = computed(() => (showAll.value ? ranked.value : ranked.value.slice(0, 8)))
const barW = (v: number) => `${Math.min(100, (v / Math.max(st.value.th.alert * 1.4, 1)) * 100)}%`
</script>

<template>
  <div class="page">
    <header class="page-h">
      <div>
        <h1>预警预测</h1>
        <p>基于舆情周声量的 1–4 周预测与分级预警 · {{ region }} · {{ subject }}</p>
      </div>
      <div class="legend-h">
        <span v-for="(c, k) in LEVEL_COLOR" :key="k"><i :style="{ background: c }"></i>{{ k }}</span>
        <em>关注线 = 历史周声量 P75，预警线 = P90</em>
      </div>
    </header>

    <div class="grid-top">
      <ChartCard title="声量监测与预测" :subtitle="`按周统计，最近完整周 ${labels.at(-1) ?? ''}`" :source="req.meta.value?.source"
        :loading="req.loading.value" :error="req.error.value" :empty="!!req.data.value && !total.some((v) => v > 0)" @retry="req.reload()">
        <template #actions>
          <div class="seg">
            <button v-for="o in [{ k: '26', l: '近半年' }, { k: '52', l: '近一年' }, { k: 'all', l: '全部' }]" :key="o.k"
              :class="{ on: range === o.k }" @click="range = o.k as any">{{ o.l }}</button>
          </div>
        </template>
        <EChart :option="mainOption" height="340px" />
      </ChartCard>

      <section class="now">
        <div class="now-h"><span>本周风险等级</span><em class="num">{{ labels.at(-1) }}</em></div>
        <div class="level" :style="{ color: LEVEL_COLOR[st.level] }"><i :style="{ background: LEVEL_COLOR[st.level] }"></i>{{ st.level }}</div>
        <div class="now-v num">{{ formatVolume(st.current) }}<small>条 / 周</small></div>
        <div class="now-sub num">较上周 {{ st.change === null ? '—' : formatPct(st.change) }} · 预警线 {{ formatVolume(st.th.alert) }}</div>

        <h4>未来 4 周预测</h4>
        <ol class="fc">
          <li v-for="(v, k) in st.fc.mean" :key="k">
            <span class="w num">{{ fcLabels[k] }}<small>{{ fcRanges[k] }}</small></span>
            <span class="bar"><b :style="{ width: barW(v), background: LEVEL_COLOR[st.fcLevels[k]] }"></b><u :style="{ left: barW(st.th.alert) }"></u></span>
            <span class="v num">{{ formatVolume(v) }}</span>
            <span class="chip" :style="{ color: LEVEL_COLOR[st.fcLevels[k]], borderColor: LEVEL_COLOR[st.fcLevels[k]] }">{{ st.fcLevels[k] }}</span>
          </li>
        </ol>
        <dl class="ver">
          <div><dt>预测模型</dt><dd>声量趋势模型 {{ MODEL_VERSION }}</dd></div>
          <div><dt>输入</dt><dd>判真舆情天级声量（按周汇总）</dd></div>
          <div><dt>数据截至</dt><dd class="num">{{ meta.asOf }}</dd></div>
        </dl>
      </section>
    </div>

    <div class="grid-bottom">
      <ChartCard title="预测准确度" subtitle="过去 26 周滚动回测，平均绝对百分比误差，越低越好" :source="req.meta.value?.source" :loading="req.loading.value">
        <div class="gain" v-if="!Number.isNaN(bt[0])">
          <b class="num">{{ (bt[0] * 100).toFixed(1) }}%</b>
          <span>提前 1 周预测声量的平均误差；提前 4 周为 {{ (bt[3] * 100).toFixed(1) }}%</span>
        </div>
        <EChart :option="btOption" height="210px" />
      </ChartCard>

      <ChartCard title="各病原预警清单" :subtitle="`${region}，按当前等级排序，点击查看该病原`" :source="req.meta.value?.source" :loading="req.loading.value">
        <div class="sum">
          <span><b class="num" style="color: var(--alert)">{{ counts.预警 }}</b> 种预警</span>
          <span><b class="num" style="color: #B07D00">{{ counts.关注 }}</b> 种关注</span>
          <span><b class="num">{{ counts.upcoming }}</b> 种预计 4 周内进入预警</span>
        </div>
        <table class="wl">
          <thead><tr><th>病原</th><th>近 12 周</th><th class="r">本周声量</th><th class="r">较上周</th><th class="r">预警线</th><th>当前</th><th>4 周内</th></tr></thead>
          <tbody>
            <tr v-for="r in listed" :key="r.code" :class="{ on: filters.pathogens.length === 1 && filters.pathogens[0] === r.code }" @click="focus(r.code)">
              <td><i class="dot" :style="{ background: r.color ?? OTHER_COLOR }"></i>{{ r.name }}</td>
              <td><Sparkline :values="r.values.slice(-12)" :color="LEVEL_COLOR[r.status.level] === STATUS.normal ? '#5B6475' : LEVEL_COLOR[r.status.level]" :width="80" :height="22" /></td>
              <td class="r num">{{ formatVolume(r.status.current) }}</td>
              <td class="r num" :class="{ up: (r.status.change ?? 0) > 0.2 }">{{ r.status.change === null ? '—' : formatPct(r.status.change) }}</td>
              <td class="r num">{{ formatVolume(r.status.th.alert) }}</td>
              <td><span class="chip" :style="{ color: LEVEL_COLOR[r.status.level], borderColor: LEVEL_COLOR[r.status.level] }">{{ r.status.level }}</span></td>
              <td><span class="chip" :style="{ color: LEVEL_COLOR[r.status.worst], borderColor: LEVEL_COLOR[r.status.worst] }">{{ r.status.worst }}</span></td>
            </tr>
          </tbody>
        </table>
        <button v-if="ranked.length > 8" class="more" @click="showAll = !showAll">{{ showAll ? '收起' : `展开全部 ${ranked.length} 种病原` }}</button>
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
