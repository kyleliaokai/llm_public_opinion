<script setup lang="ts">
import type { EChartsOption } from 'echarts'
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { getSymptoms, getVeracitySamples, getVeracitySummary } from '@/api/endpoints'
import type { SymptomData, VeracityLabel, VeracitySummary } from '@/api/types'
import EChart from '@/components/charts/EChart.vue'
import ChartCard from '@/components/common/ChartCard.vue'
import SourceBadge from '@/components/common/SourceBadge.vue'
import { useAsync } from '@/composables/useAsync'
import { LABEL_COLOR, LABEL_NAME, LEADS, type Label } from '@/mock/veracity'
import { useFiltersStore } from '@/stores/filters'
import { SEQ_RAMP } from '@/theme/chart'
import { addDays, daysBetween } from '@/utils/date'
import { formatVolume } from '@/utils/format'
import { loadCursorPage } from '@/utils/cursor'

const router = useRouter()
const filters = useFiltersStore()
const tab = ref<'veracity' | 'clues'>('veracity')

const veracityEnabled = () => tab.value === 'veracity'
const cluesEnabled = () => tab.value === 'clues'
const stats = useAsync((signal) => getVeracitySummary(filters.params(), signal), () => filters.params(),
  { datasets: ['veracity'], enabled: veracityEnabled }, { enabled: veracityEnabled })
const emptySummary: VeracitySummary = {
  sum: { total: 0, true: 0, false: 0, uncertain: 0, unknown: 0 }, daily: [], platforms: [], pathogens: [],
  completed_days: 0, expected_days: 0, complete: false,
}
const S = computed(() => stats.data.value ?? emptySummary)
const hasStats = computed(() => S.value.completed_days > 0)
const canShowPublished = computed(() => !!S.value.coverage_end && !S.value.completed_days && !S.value.stale)
function showPublished() {
  const end = S.value.coverage_end
  if (end) {
    const start = addDays(end, -29)
    filters.setCustom(S.value.coverage_start && start < S.value.coverage_start ? S.value.coverage_start : start, end)
  }
}
const share = (n: number) => S.value.sum.total ? n / S.value.sum.total : 0
const order: Label[] = ['true', 'uncertain', 'false']
const labelNames: Record<VeracityLabel, string> = { ...LABEL_NAME, unknown: '未分类' }
const labelColors: Record<VeracityLabel, string> = { ...LABEL_COLOR, unknown: '#88909C' }
const trendDays = computed(() => S.value.daily.flatMap((day, index, days) => {
  const previous = days[index - 1]
  return previous && daysBetween(previous.date, day.date) > 1
    ? [{ ...emptySummary.sum, date: addDays(previous.date, 1) }, day] : [day]
}))

const trendOption = computed<EChartsOption>(() => ({
  grid: { left: 8, right: 8, top: 30, bottom: 4, containLabel: true },
  legend: { top: 0, left: 0 },
  tooltip: { trigger: 'axis', valueFormatter: (v: any) => `${(Number(v) * 100).toFixed(1)}%` },
  xAxis: { type: 'category', data: trendDays.value.map((day) => day.date), show: false },
  yAxis: { type: 'value', axisLabel: { formatter: (v: number) => `${Math.round(v * 100)}%` } },
  series: [
    { name: '判假率', type: 'line', symbol: 'none', data: trendDays.value.map((d) => d.total ? d.false / d.total : null), lineStyle: { color: LABEL_COLOR.false, width: 2 }, itemStyle: { color: LABEL_COLOR.false } },
    { name: '存疑率', type: 'line', symbol: 'none', data: trendDays.value.map((d) => d.total ? d.uncertain / d.total : null), lineStyle: { color: LABEL_COLOR.uncertain, width: 2 }, itemStyle: { color: LABEL_COLOR.uncertain } },
  ],
}))

const labelFilter = ref<Label | 'all'>('all')
const cursors = ref<(string | null)[]>([null])
let sampleRequest = 0
watch(() => [filters.params(), labelFilter.value], () => { cursors.value = [null]; sampleRequest += 1 }, { deep: true, flush: 'sync' })
onBeforeUnmount(() => { sampleRequest += 1 })
async function loadSamples(signal: AbortSignal) {
  const request = ++sampleRequest
  const params = { ...filters.params(), label: labelFilter.value, size: 20 }
  return loadCursorPage((cursor) => getVeracitySamples({ ...params, cursor }, signal), cursors.value[cursors.value.length - 1] ?? null,
    () => request === sampleRequest && !signal.aborted, '样本')
}
const samples = useAsync(loadSamples, () => [filters.params(), labelFilter.value, cursors.value],
  { datasets: ['domestic', 'overseas', 'veracity'], enabled: veracityEnabled }, { enabled: veracityEnabled })
const shownSamples = computed(() => samples.data.value?.items ?? [])
const sampleNote = computed(() => samples.meta.value?.note?.split('；')
  .filter(note => !note.includes('样本来自 MySQL 新闻表')).join('；') || undefined)
function nextPage() {
  const cursor = samples.data.value?.next_cursor
  if (cursor && !samples.loading.value) cursors.value = [...cursors.value, cursor]
}
function previousPage() {
  if (cursors.value.length > 1 && !samples.loading.value) cursors.value = cursors.value.slice(0, -1)
}

/* ---------- 线索发现 ---------- */
const emptySymptoms: SymptomData = { symptoms: [], provinces: [], cells: [], completed_days: 0,
  expected_days: 0, available_cells: 0, missing_cells: 0, invalid_cells: 0, reason: null }
const symptoms = useAsync((signal) => getSymptoms(filters.params(), signal), () => filters.params(),
  { datasets: ['daily_count'], enabled: cluesEnabled }, { enabled: cluesEnabled })
const symptomData = computed(() => symptoms.data.value ?? emptySymptoms)
const heatOption = computed<EChartsOption>(() => {
  const current = symptomData.value
  const data = current.cells.filter((cell) => cell.count !== null).map((cell) => [
    current.provinces.findIndex((province) => province.code === cell.province),
    current.symptoms.indexOf(cell.symptom), cell.count as number,
  ])
  const max = Math.max(1, ...data.map((point) => point[2]!))
  return {
    grid: { left: 8, right: 8, top: 8, bottom: 40, containLabel: true },
    tooltip: {
      formatter: (p: any) => `${current.provinces[p.value[0]]!.name} · ${current.symptoms[p.value[1]]}<br/>症状声量 <b>${formatVolume(p.value[2])}</b>`,
    },
    xAxis: { type: 'category', data: current.provinces.map((province) => province.name.replace(/省|市|自治区|壮族|维吾尔|回族|特别行政区/g, '')), splitArea: { show: false }, axisLabel: { interval: 0, fontSize: 11 } },
    yAxis: { type: 'category', data: current.symptoms },
    dataZoom: [{ type: 'inside', yAxisIndex: 0, startValue: 0, endValue: 11, filterMode: 'filter' }],
    visualMap: { min: 0, max, calculable: false, orient: 'horizontal', left: 'center', bottom: 0, itemHeight: 120, itemWidth: 8,
      inRange: { color: ['#F1F3F6', ...SEQ_RAMP] }, text: ['高', '低'], formatter: () => '' },
    series: [{ type: 'heatmap', data, itemStyle: { borderColor: '#fff', borderWidth: 2, borderRadius: 3 }, emphasis: { itemStyle: { borderColor: '#0E1726', borderWidth: 1 } } }],
  }
})

function investigate(l: (typeof LEADS)[number]) {
  router.push({ path: '/agent', query: { ...router.currentRoute.value.query, ask: `研判${l.where}${l.pathogen}声量突增的风险` } })
}
</script>

<template>
  <div class="page">
    <header class="page-h">
      <div>
        <h1>真伪与线索</h1>
        <p>先剔除与病原无关或无法核实的内容，再从可信舆情中发现声量突增与症状聚集</p>
      </div>
      <div class="tabs">
        <button :class="{ on: tab === 'veracity' }" @click="tab = 'veracity'">真伪研判</button>
        <button :class="{ on: tab === 'clues' }" @click="tab = 'clues'">线索发现<em class="num">{{ LEADS.filter((l) => l.level === 'alert').length }}</em></button>
      </div>
    </header>

    <template v-if="tab === 'veracity'">
      <section class="verdict">
        <div class="v-head">
          <div>
            <span class="lbl">全量真伪统计</span>
            <b class="num">{{ hasStats ? formatVolume(S.sum.total) : '—' }}</b><small>条</small>
          </div>
          <SourceBadge source="real" />
        </div>
        <div class="split">
          <div v-for="l in order" :key="l" class="seg-bar" :style="{ flex: S.sum[l], background: LABEL_COLOR[l] }" :title="`${LABEL_NAME[l]} ${S.sum[l]}`"></div>
          <div v-if="S.sum.unknown" class="seg-bar" :style="{ flex: S.sum.unknown, background: labelColors.unknown }" :title="`未分类 ${S.sum.unknown}`"></div>
        </div>
        <div class="split-legend">
          <div v-for="l in order" :key="l" class="sl">
            <i :style="{ background: LABEL_COLOR[l] }"></i>
            <span>{{ LABEL_NAME[l] }}</span>
            <b class="num">{{ hasStats && S.sum.total ? (share(S.sum[l]) * 100).toFixed(1) + '%' : '—' }}</b>
            <em class="num">{{ hasStats ? formatVolume(S.sum[l]) : '—' }} 条</em>
          </div>
          <div class="sl model">
            <span>模型名称</span><b>MoritzLaurer</b>
          </div>
        </div>
        <p v-if="stats.loading.value" class="foot">正在加载判定统计…</p>
        <p v-else-if="stats.error.value" class="foot">加载失败：{{ stats.error.value }}</p>
        <p v-else class="foot">{{ stats.meta.value?.note }}<template v-if="S.sum.unknown"> 未分类 {{ formatVolume(S.sum.unknown) }} 条，计入记录总数。</template></p>
        <el-button v-if="canShowPublished" size="small" :disabled="stats.loading.value" @click="showPublished">查看最近已发布的 30 天</el-button>
      </section>

      <div class="grid3">
        <ChartCard title="判假率与存疑率走势" source="real" :loading="stats.loading.value" :has-data="!!S.sum.total" :error="stats.error.value" :empty="!S.sum.total" @retry="stats.reload()"><EChart :option="trendOption" height="200px" /></ChartCard>
        <ChartCard title="各平台判假率" subtitle="判假条数 / 分类记录条数" source="real" :loading="stats.loading.value" :has-data="!!S.platforms.length" :error="stats.error.value" :empty="!S.platforms.length" @retry="stats.reload()">
          <ul class="rank">
            <li v-for="p in S.platforms.slice(0, 7)" :key="p.name"><span class="nm">{{ p.name }}</span>
              <span class="bar"><i :style="{ width: (p.rate / (S.platforms[0]?.rate || 1)) * 100 + '%' }"></i></span><b class="num">{{ (p.rate * 100).toFixed(1) }}%</b></li>
          </ul>
        </ChartCard>
        <ChartCard title="各病原判假率" source="real" :loading="stats.loading.value" :has-data="!!S.pathogens.length" :error="stats.error.value" :empty="!S.pathogens.length" @retry="stats.reload()">
          <ul class="rank">
            <li v-for="p in S.pathogens" :key="p.name"><span class="nm">{{ p.name }}</span>
              <span class="bar"><i :style="{ width: (p.rate / (S.pathogens[0]?.rate || 1)) * 100 + '%' }"></i></span><b class="num">{{ (p.rate * 100).toFixed(1) }}%</b></li>
          </ul>
        </ChartCard>
      </div>

      <ChartCard title="判定样本" :subtitle="labelFilter === 'all' ? '三类混合展示' : ''" source="real"
        :loading="samples.loading.value" :has-data="!!shownSamples.length" :error="samples.error.value" :note="sampleNote" @retry="samples.reload()">
        <template #actions>
          <div class="seg">
            <button :class="{ on: labelFilter === 'all' }" @click="labelFilter = 'all'">全部</button>
            <button v-for="l in order" :key="l" :class="{ on: labelFilter === l }" @click="labelFilter = l">{{ LABEL_NAME[l] }}</button>
          </div>
        </template>
        <el-table :data="shownSamples" size="small" row-key="id" max-height="460"
          :empty-text="samples.data.value?.next_cursor ? '当前批次未找到匹配样本，可继续查找' : '当前筛选范围内暂无数据'">
          <el-table-column type="expand" width="32">
            <template #default>
              <div class="why">
                <div>
                  <h5>判定依据</h5>
                  <ol><li>源表未提供判定依据</li></ol>
                </div>
                <div>
                  <h5>核验</h5>
                  <ul class="checks">
                    <li><span class="ck u">?</span><b>暂无核验信息</b><em>源表未提供</em></li>
                  </ul>
                </div>
              </div>
            </template>
          </el-table-column>
          <el-table-column label="判定" width="74">
            <template #default="{ row }"><span class="lab" :style="{ color: labelColors[row.label as VeracityLabel], borderColor: labelColors[row.label as VeracityLabel] }">{{ labelNames[row.label as VeracityLabel] }}</span></template>
          </el-table-column>
          <el-table-column label="置信度" width="110">
            <template #default="{ row }"><span class="conf"><i :style="{ width: (row.confidence ?? 0) * 100 + '%', background: labelColors[row.label as VeracityLabel] }"></i></span><span class="num cv">{{ row.confidence === null ? '—' : row.confidence.toFixed(2) }}</span></template>
          </el-table-column>
          <el-table-column prop="headline" label="原文" min-width="380" show-overflow-tooltip />
          <el-table-column prop="pathogen" label="关键字" width="110" />
          <el-table-column prop="source" label="来源" width="120" show-overflow-tooltip />
          <el-table-column prop="place" label="地区" width="110" />
          <el-table-column label="发布时间" width="100"><template #default="{ row }"><span class="num">{{ row.pub_date ?? row.pub_time.slice(0, 10) }}</span></template></el-table-column>
        </el-table>
        <div class="foot">
          <el-button size="small" :disabled="samples.loading.value || cursors.length === 1" @click="previousPage">上一页</el-button>
          <span> 第 {{ cursors.length }} 页 </span>
          <el-button size="small" :disabled="samples.loading.value || !samples.data.value?.next_cursor" @click="nextPage">{{ !shownSamples.length && samples.data.value?.next_cursor ? '继续查找' : '下一页' }}</el-button>
        </div>
      </ChartCard>
    </template>

    <template v-else>
      <div class="clue-grid">
        <ChartCard title="潜在早期线索" subtitle="声量突增与症状聚集同时出现的地区" source="mock">
          <div class="leads">
            <article v-for="l in LEADS" :key="l.id" class="lead" :class="l.level">
              <header>
                <span class="lv">{{ l.level === 'alert' ? '优先研判' : l.level === 'excluded' ? '已排除' : '持续关注' }}</span>
                <b>{{ l.where }} {{ l.pathogen }}</b>
                <span class="num up">▲ {{ ((l.ratio - 1) * 100).toFixed(0) }}%</span>
                <span class="num z">z = {{ l.z.toFixed(1) }}</span>
                <span class="num since">自 {{ l.since }}</span>
              </header>
              <p>{{ l.summary }}</p>
              <div v-if="l.symptoms.length" class="syms"><span v-for="s in l.symptoms" :key="s">{{ s }}</span></div>
              <ul class="ev"><li v-for="e in l.evidence" :key="e">“{{ e }}”</li></ul>
              <footer>
                <span v-if="l.level === 'excluded'" class="ex-note">原文判定：判假，置信度 0.91</span>
                <el-button v-else size="small" @click="investigate(l)">交给智能体研判</el-button>
              </footer>
            </article>
          </div>
        </ChartCard>
        <ChartCard title="症状聚集" subtitle="所选时间内各省症状声量" :source="symptoms.meta.value?.source"
          :loading="symptoms.loading.value" :has-data="!!symptomData.available_cells" :error="symptoms.error.value" :note="symptoms.meta.value?.note"
          :empty="!!symptoms.data.value && !symptomData.available_cells"
          :empty-text="symptomData.reason ?? '暂无症状统计数据'" @retry="symptoms.reload()">
          <EChart :option="heatOption" height="420px" />
          <p class="foot">数据来自 MySQL 声量表；滚轮查看其他症状。</p>
        </ChartCard>
      </div>
    </template>
  </div>
</template>

<style scoped>
.page { padding: 18px 20px 28px; display: flex; flex-direction: column; gap: var(--gap); min-width: 1280px; }
.page-h { display: flex; align-items: flex-end; justify-content: space-between; margin-bottom: 4px; }
.page-h h1 { margin: 0; font-size: 20px; font-weight: 600; }
.page-h p { margin: 4px 0 0; color: var(--ink-2); font-size: 12.5px; }
.tabs { display: flex; gap: 2px; border-bottom: 1px solid var(--line); }
.tabs button { border: none; background: none; padding: 6px 14px; font-size: 13px; color: var(--ink-2); cursor: pointer; display: flex; gap: 6px; align-items: center; }
.tabs button.on { color: var(--ink); font-weight: 600; box-shadow: inset 0 -2px 0 var(--ink); }
.tabs em { font-style: normal; font-size: 11px; background: var(--alert); color: #fff; border-radius: 999px; padding: 0 6px; line-height: 16px; }

.verdict { border: 1px solid var(--line); border-radius: var(--radius); padding: 16px 18px 18px; }
.v-head { display: flex; justify-content: space-between; align-items: flex-start; }
.lbl { font-size: 12px; color: var(--ink-2); display: block; }
.v-head b { font-size: 34px; font-weight: 300; letter-spacing: -.5px; }
.v-head small { color: var(--ink-3); margin-left: 4px; }
.badge-mock { font-size: 10px; color: var(--mock-fg); background: var(--mock-bg); padding: 1px 6px; border-radius: 4px; }
.split { display: flex; gap: 2px; height: 22px; margin: 12px 0 12px; }
.seg-bar:first-child { border-radius: 4px 0 0 4px; }
.seg-bar:last-child { border-radius: 0 4px 4px 0; }
.split-legend { display: flex; gap: 36px; }
.sl { display: grid; grid-template-columns: 10px auto; column-gap: 6px; align-items: center; font-size: 12px; color: var(--ink-2); }
.sl i { width: 10px; height: 10px; border-radius: 2px; }
.sl b { grid-column: 2; font-size: 22px; font-weight: 300; color: var(--ink); }
.sl em { grid-column: 2; font-style: normal; font-size: 11px; color: var(--ink-3); }
.sl.model { margin-left: auto; grid-template-columns: auto; text-align: right; }
.sl.model b { grid-column: 1; font-size: 13px; font-weight: 500; }
.sl.model em { grid-column: 1; }

.grid3 { display: grid; grid-template-columns: 1.2fr 1fr 1fr; gap: var(--gap); }
.rank { list-style: none; margin: 0; padding: 0; }
.rank li { display: grid; grid-template-columns: 96px 1fr 48px; gap: 8px; align-items: center; font-size: 12px; padding: 4px 0; }
.rank .nm { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.rank .bar { height: 6px; background: var(--track); border-radius: 3px; overflow: hidden; }
.rank .bar i { display: block; height: 100%; background: var(--alert); opacity: .8; border-radius: 3px; }
.rank b { text-align: right; font-weight: 500; }
.seg { display: flex; border: 1px solid var(--line); border-radius: 6px; overflow: hidden; }
.seg button { border: none; background: var(--bg); padding: 3px 10px; font-size: 12px; color: var(--ink-2); cursor: pointer; }
.seg button.on { background: var(--ink); color: #fff; }
.lab { font-size: 11px; border: 1px solid; border-radius: 4px; padding: 0 6px; }
.conf { display: inline-block; width: 56px; height: 5px; background: var(--track); border-radius: 3px; overflow: hidden; vertical-align: middle; }
.conf i { display: block; height: 100%; }
.cv { margin-left: 6px; font-size: 11.5px; }
.why { display: grid; grid-template-columns: 1fr 1fr; gap: 28px; padding: 6px 12px 10px 40px; }
.why h5 { margin: 0 0 6px; font-size: 12px; }
.why ol { margin: 0; padding-left: 18px; font-size: 12px; color: var(--ink-2); line-height: 1.8; }
.checks { list-style: none; margin: 0; padding: 0; font-size: 12px; }
.checks li { display: grid; grid-template-columns: 18px 90px 1fr; gap: 6px; align-items: center; padding: 3px 0; }
.ck { width: 16px; height: 16px; border-radius: 50%; display: inline-flex; align-items: center; justify-content: center; font-size: 10px; color: #fff; }
.ck.y { background: var(--primary); } .ck.n { background: var(--alert); } .ck.u { background: var(--ink-3); }
.checks em { font-style: normal; color: var(--ink-2); }

.clue-grid { display: grid; grid-template-columns: 1fr 1fr; gap: var(--gap); align-items: start; }
.leads { display: flex; flex-direction: column; gap: 10px; }
.lead { border: 1px solid var(--line); border-radius: 8px; padding: 12px 14px; }
.lead.alert { border-color: rgba(229, 72, 77, .45); }
.lead header { display: flex; align-items: baseline; gap: 10px; flex-wrap: wrap; }
.lv { font-size: 11px; padding: 0 6px; border-radius: 4px; background: var(--track); color: var(--ink-2); }
.lead.alert .lv { background: var(--alert); color: #fff; }
.lead header b { font-size: 14px; }
.up { color: var(--alert); font-weight: 600; font-size: 12.5px; }
.z, .since { font-size: 11.5px; color: var(--ink-3); }
.since { margin-left: auto; }
.lead p { margin: 6px 0; font-size: 12.5px; color: var(--ink-2); }
.syms { display: flex; gap: 4px; }
.syms span { font-size: 11px; background: var(--track); padding: 1px 6px; border-radius: 3px; }
.ev { margin: 8px 0 0; padding: 0; list-style: none; font-size: 12px; color: var(--ink); border-left: 2px solid var(--line); padding-left: 10px; }
.ev li { margin: 2px 0; }
.lead footer { margin-top: 8px; display: flex; justify-content: flex-end; }
.lead.excluded { background: #FAFBFC; }
.lead.excluded header b, .lead.excluded .up { color: var(--ink-3); text-decoration: line-through; }
.lead.excluded .lv { background: var(--ink-3); color: #fff; }
.ex-note { font-size: 12px; color: var(--ink-3); }
.foot { margin: 6px 0 0; font-size: 11.5px; color: var(--ink-3); }
</style>
