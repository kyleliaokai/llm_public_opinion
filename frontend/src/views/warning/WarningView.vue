<script setup lang="ts">
import type { EChartsOption } from 'echarts'
import { computed, ref } from 'vue'
import EChart from '@/components/charts/EChart.vue'
import ChartCard from '@/components/common/ChartCard.vue'
import { backtest, dims, FORECAST_TYPES, history, latestForecast, LEVEL_COLOR, WARN_META, wk } from '@/mock/warning'
import { INK, INK_2, STATUS } from '@/theme/chart'

const D = dims()
const region = ref(D.regions[0]?.code ?? 'South')
const indicator = ref(D.indicators[0])
const ftype = ref(D.types.includes('clinical_opinion') ? 'clinical_opinion' : D.types[0])
const range = ref<'52' | '104' | 'all'>('52')

const hist = computed(() => history(region.value))
const fc = computed(() => latestForecast(region.value, ftype.value))
const threshold = computed(() => hist.value[0]?.threshold_rate ?? 0)
const shown = computed(() => (range.value === 'all' ? hist.value : hist.value.slice(-Number(range.value))))
const last = computed(() => hist.value.at(-1))
const pct = (v: number | null | undefined, d = 1) => (v == null ? '—' : `${(v * 100).toFixed(d)}%`)

const mainOption = computed<EChartsOption>(() => {
  const h = shown.value
  const f = fc.value
  const hl = h.map((r) => wk(r.year, r.week))
  const fl = f.map((r) => wk(r.year, r.week)).filter((l) => !hl.includes(l))
  const labels = [...hl, ...fl]
  const originLabel = f[0] ? wk(f[0].origin_year, f[0].origin_week) : hl.at(-1)!
  const oi = Math.max(hl.indexOf(originLabel), 0)
  // background bands: contiguous runs of 关注/预警 weeks
  const bands: any[] = []
  let i = 0
  while (i < h.length) {
    const lv = h[i].level_name
    let j = i
    while (j + 1 < h.length && h[j + 1].level_name === lv) j++
    if (lv !== '常态') bands.push([{ xAxis: labels[i], itemStyle: { color: LEVEL_COLOR[lv], opacity: 0.14 } }, { xAxis: labels[Math.min(j + 1, labels.length - 1)] }])
    i = j + 1
  }
  const fcByLabel = new Map(f.map((r) => [wk(r.year, r.week), r.predicted_rate]))
  return {
    grid: { left: 8, right: 16, top: 36, bottom: 28, containLabel: true },
    legend: { top: 0, left: 0, data: ['实际值', `预测（${FORECAST_TYPES[ftype.value]}）`] },
    tooltip: {
      trigger: 'axis',
      valueFormatter: (v: any) => (v == null ? '—' : `${(Number(v) * 100).toFixed(2)}%`),
    },
    xAxis: { type: 'category', data: labels, boundaryGap: false, axisLabel: { interval: Math.ceil(labels.length / 10) } },
    yAxis: { type: 'value', axisLabel: { formatter: (v: number) => `${(v * 100).toFixed(0)}%` } },
    dataZoom: [{ type: 'inside' }],
    series: [
      {
        name: '实际值', type: 'line', data: [...h.map((r) => r.actual_rate), ...f.map(() => null)], symbol: 'none',
        lineStyle: { color: INK, width: 2 }, itemStyle: { color: INK },
        markArea: { silent: true, data: bands },
        markLine: {
          silent: true, symbol: 'none', lineStyle: { color: STATUS.alert, type: 'dashed', width: 1 },
          label: { formatter: `预警阈值 ${pct(threshold.value, 2)}`, color: STATUS.alert, position: 'insideStartTop' },
          data: [{ yAxis: threshold.value }],
        },
      },
      {
        name: `预测（${FORECAST_TYPES[ftype.value]}）`, type: 'line',
        data: labels.map((l, k) => (k === oi ? h[oi]?.actual_rate ?? null : fcByLabel.get(l) ?? null)),
        connectNulls: true,
        lineStyle: { color: '#2B3A8C', width: 2, type: 'dashed' }, itemStyle: { color: '#2B3A8C' }, symbol: 'circle', symbolSize: 7,
        markLine: { silent: true, symbol: 'none', lineStyle: { color: '#C3C7CF', type: 'solid' }, label: { formatter: `预测起点 ${originLabel}`, color: INK_2 }, data: [{ xAxis: originLabel }] },
      },
    ],
  }
})

const bt = computed(() => backtest(region.value))
const gain = computed(() => {
  const a = bt.value.clinical?.[0]?.mae
  const b = bt.value.clinical_opinion?.[0]?.mae
  return a && b ? (a - b) / a : null
})
const btOption = computed<EChartsOption>(() => ({
  grid: { left: 8, right: 8, top: 34, bottom: 4, containLabel: true },
  legend: { top: 0, left: 0 },
  tooltip: { trigger: 'axis', valueFormatter: (v: any) => `${Number(v).toFixed(2)} 个百分点` },
  xAxis: { type: 'category', data: ['提前 1 周', '提前 2 周', '提前 3 周', '提前 4 周'] },
  yAxis: { type: 'value', axisLabel: { formatter: (v: number) => `${v}` } },
  series: Object.entries(bt.value).map(([type, rows]) => ({
    name: FORECAST_TYPES[type] ?? type, type: 'bar', barWidth: 18, barGap: '30%',
    itemStyle: { color: type === 'clinical_opinion' ? '#2B3A8C' : '#B9C0D6', borderRadius: [4, 4, 0, 0] },
    data: rows.map((r) => Number(r.mae.toFixed(3))),
  })),
}))

const runs = computed(() => {
  const out: { level: string; from: string; to: string; weeks: number; peak: number }[] = []
  const h = hist.value
  let i = 0
  while (i < h.length) {
    let j = i
    while (j + 1 < h.length && h[j + 1].level_name === h[i].level_name) j++
    if (h[i].level_name !== '常态') {
      out.push({ level: h[i].level_name, from: wk(h[i].year, h[i].week), to: wk(h[j].year, h[j].week), weeks: j - i + 1,
        peak: Math.max(...h.slice(i, j + 1).map((r) => r.actual_rate ?? 0)) })
    }
    i = j + 1
  }
  return out.reverse().slice(0, 4)
})

const yearMarks = computed(() => {
  const out: { i: number; y: number }[] = []
  hist.value.forEach((r, i) => { if (i === 0 || r.year !== hist.value[i - 1].year) out.push({ i, y: r.year }) })
  return out
})
</script>

<template>
  <div class="page">
    <header class="page-h">
      <div>
        <h1>预警预测</h1>
        <p>{{ D.regions.find((r) => r.code === region)?.name }}地区 {{ indicator }}（流感样病例占比）周度监测与 1–4 周预测</p>
      </div>
      <div class="controls">
        <label>地区<el-select v-model="region" style="width: 110px"><el-option v-for="r in D.regions" :key="r.code" :label="r.name" :value="r.code" /></el-select></label>
        <label>指标<el-select v-model="indicator" style="width: 100px"><el-option v-for="i in D.indicators" :key="i" :label="i" :value="i" /></el-select></label>
        <label>预测模型<el-select v-model="ftype" style="width: 130px"><el-option v-for="t in D.types" :key="t" :label="FORECAST_TYPES[t] ?? t" :value="t" /></el-select></label>
      </div>
    </header>

    <div class="grid-top">
      <ChartCard title="监测值与预测" :subtitle="`数据截至 ${WARN_META.clinical_end_week}，背景色为当周风险等级`" source="real">
        <template #actions>
          <div class="seg">
            <button v-for="o in [{ k: '52', l: '近一年' }, { k: '104', l: '近两年' }, { k: 'all', l: '全部' }]" :key="o.k"
              :class="{ on: range === o.k }" @click="range = o.k as any">{{ o.l }}</button>
          </div>
        </template>
        <EChart :option="mainOption" height="340px" />
      </ChartCard>

      <section class="now">
        <div class="now-h">
          <span>本周风险等级</span>
          <em>{{ last ? wk(last.year, last.week) : '' }}</em>
        </div>
        <div class="level" :style="{ color: LEVEL_COLOR[last?.level_name ?? '常态'] }">
          <i :style="{ background: LEVEL_COLOR[last?.level_name ?? '常态'] }"></i>{{ last?.level_name }}
        </div>
        <div class="now-v num">{{ pct(last?.actual_rate, 2) }}<small>ILI 占比</small></div>
        <div class="now-sub">阈值 {{ pct(threshold, 2) }}</div>

        <h4>未来 4 周（{{ FORECAST_TYPES[ftype] }}）</h4>
        <ol class="fc">
          <li v-for="r in fc" :key="r.horizon">
            <span class="w num">{{ wk(r.year, r.week) }}</span>
            <span class="bar"><b :style="{ width: Math.min(100, ((r.predicted_rate ?? 0) / (threshold * 1.6)) * 100) + '%', background: LEVEL_COLOR[r.level_name] }"></b>
              <u :style="{ left: (1 / 1.6) * 100 + '%' }"></u></span>
            <span class="v num">{{ pct(r.predicted_rate) }}</span>
            <span class="chip" :style="{ color: LEVEL_COLOR[r.level_name], borderColor: LEVEL_COLOR[r.level_name] }">{{ r.level_name }}</span>
          </li>
        </ol>
        <dl class="ver">
          <div><dt>模型版本</dt><dd>{{ fc[0]?.model_version }}</dd></div>
          <div><dt>规则版本</dt><dd>{{ fc[0]?.rule_version }}</dd></div>
          <div><dt>舆情数据完整至</dt><dd>{{ WARN_META.opinion_complete_week }}</dd></div>
        </dl>
      </section>
    </div>

    <div class="grid-bottom">
      <ChartCard title="加入舆情后，预测准了多少" subtitle="历史回测平均绝对误差（百分点），越低越好" source="real">
        <div class="gain" v-if="gain !== null">
          <b class="num" :class="{ worse: gain < 0 }">{{ gain >= 0 ? '−' : '+' }}{{ Math.abs(gain * 100).toFixed(1) }}%</b>
          <span>提前 1 周预测的平均误差{{ gain >= 0 ? '降低' : '升高' }}（临床 + 舆情 对比 仅临床）</span>
        </div>
        <EChart :option="btOption" height="220px" />
      </ChartCard>

      <ChartCard title="风险等级时间轴" :subtitle="`共 ${hist.length} 周`" source="real">
        <div class="timeline">
          <div class="strip">
            <i v-for="(r, i) in hist" :key="i" :style="{ background: LEVEL_COLOR[r.level_name] }" :title="`${wk(r.year, r.week)}  ${r.level_name}  ${pct(r.actual_rate, 2)}`"></i>
          </div>
          <div class="years">
            <span v-for="m in yearMarks" :key="m.y" :style="{ left: (m.i / hist.length) * 100 + '%' }">{{ m.y }}</span>
          </div>
          <h4 class="recent-h">最近的关注/预警时段</h4>
          <ul class="runs">
            <li v-for="r in runs" :key="r.from"><i :style="{ background: LEVEL_COLOR[r.level] }"></i>
              <b>{{ r.level }}</b><span class="num">{{ r.from }} — {{ r.to }}</span><em class="num">{{ r.weeks }} 周，峰值 {{ pct(r.peak, 1) }}</em></li>
          </ul>
          <div class="legend">
            <span v-for="(c, k) in LEVEL_COLOR" :key="k"><i :style="{ background: c }"></i>{{ k }}
              <b class="num">{{ hist.filter((r) => r.level_name === k).length }} 周</b></span>
          </div>
        </div>
      </ChartCard>
    </div>
  </div>
</template>

<style scoped>
.page { padding: 18px 20px 28px; display: flex; flex-direction: column; gap: var(--gap); min-width: 1280px; }
.page-h { display: flex; align-items: flex-end; justify-content: space-between; gap: 16px; margin-bottom: 4px; }
.page-h h1 { margin: 0; font-size: 20px; font-weight: 600; letter-spacing: .3px; }
.page-h p { margin: 4px 0 0; color: var(--ink-2); font-size: 12.5px; }
.controls { display: flex; gap: 14px; }
.controls label { display: flex; align-items: center; gap: 6px; font-size: 12px; color: var(--ink-3); }
.grid-top { display: grid; grid-template-columns: minmax(0, 1fr) 320px; gap: var(--gap); }
.grid-bottom { display: grid; grid-template-columns: 1fr 1fr; gap: var(--gap); }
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
.fc { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 8px; }
.fc li { display: grid; grid-template-columns: 64px 1fr 46px 40px; gap: 8px; align-items: center; font-size: 12px; }
.fc .w { color: var(--ink-2); }
.fc .bar { position: relative; height: 6px; background: var(--track); border-radius: 3px; }
.fc .bar b { position: absolute; left: 0; top: 0; bottom: 0; border-radius: 3px; }
.fc .bar u { position: absolute; top: -3px; bottom: -3px; width: 1px; background: var(--alert); }
.fc .v { text-align: right; }
.chip { font-size: 11px; border: 1px solid; border-radius: 4px; text-align: center; line-height: 16px; }
.ver { margin: auto 0 0; padding-top: 16px; display: flex; flex-direction: column; gap: 6px; border-top: 1px solid var(--line-soft); }
.ver div { display: flex; justify-content: space-between; gap: 10px; font-size: 11.5px; }
.ver dt { color: var(--ink-3); }
.ver dd { margin: 0; color: var(--ink-2); text-align: right; word-break: break-all; }

.gain { display: flex; align-items: baseline; gap: 10px; margin-bottom: 4px; }
.gain b { font-size: 30px; font-weight: 300; color: var(--primary); }
.gain b.worse { color: var(--alert); }
.gain span { font-size: 12px; color: var(--ink-2); }
.timeline { padding-top: 18px; }
.strip { display: flex; height: 34px; border-radius: 4px; overflow: hidden; }
.strip i { flex: 1; }
.years { position: relative; height: 22px; font-size: 11px; color: var(--ink-3); }
.years span { position: absolute; top: 4px; border-left: 1px solid var(--line); padding-left: 4px; }
.recent-h { margin: 18px 0 8px; font-size: 12.5px; font-weight: 600; }
.runs { list-style: none; margin: 0; padding: 0; }
.runs li { display: grid; grid-template-columns: 10px 34px 180px 1fr; gap: 8px; align-items: center; font-size: 12px; padding: 5px 0; border-top: 1px solid var(--line-soft); }
.runs li i { width: 10px; height: 10px; border-radius: 2px; }
.runs em { font-style: normal; color: var(--ink-3); }
.legend { display: flex; gap: 20px; margin-top: 14px; font-size: 12px; color: var(--ink-2); }
.legend span { display: flex; align-items: center; gap: 6px; }
.legend i { width: 10px; height: 10px; border-radius: 2px; }
.legend b { font-weight: 500; color: var(--ink); }
</style>
