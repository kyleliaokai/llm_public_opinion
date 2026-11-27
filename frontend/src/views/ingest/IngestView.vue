<script setup lang="ts">
import type { EChartsOption } from 'echarts'
import { computed, ref, watch } from 'vue'
import { getIngestDictionaries, getIngestStatus } from '@/api/endpoints'
import EChart from '@/components/charts/EChart.vue'
import ChartCard from '@/components/common/ChartCard.vue'
import { useAsync } from '@/composables/useAsync'
import { formatDateTime, formatVolume } from '@/utils/format'

const tab = ref<'status' | 'dict'>('status')
const { data, loading, error, reload } = useAsync(() => getIngestStatus({ log_limit: 20 }), [],
  { datasets: ['ingest', 'veracity', 'daily_count', 'domestic', 'overseas'] })
const { data: dictionary, loading: dictLoading, error: dictError, reload: reloadDict } = useAsync(
  () => getIngestDictionaries({ limit: 100 }), [], { datasets: ['daily_count'], enabled: () => tab.value === 'dict' },
)
watch(tab, (value) => { if (value === 'dict' && !dictLoading.value) void reloadDict() })

const pendingNote = computed(() => {
  const coverage = dictionary.value?.pending_coverage
  if (!coverage) return '声量表未匹配的词，最多展示 100 项'
  return `按已发布分区统计；当前规则完成 ${coverage.completed_days}/${coverage.expected_days ?? '—'} 天，${coverage.complete ? '已补齐' : '分批补齐中'}；最多展示 100 项`
})
const tables = computed(() => data.value?.tables ?? [])
const daily = computed(() => data.value?.daily ?? [])
const nodes = computed(() => {
  const pending = { status: 'todo', label: '等待同步记录' }
  const mysql = data.value?.direct ? { status: 'ok', label: '已连接' } : data.value?.tasks.mysql ?? pending
  const veracity = data.value?.tasks.veracity ?? pending
  const counts = (key: string) => tables.value.find((table) => table.key === key)?.rows
  const volume = (key: string) => counts(key) == null ? '—' : formatVolume(counts(key)!)
  return [
    { name: '原始舆情采集', where: '上游采集系统', status: 'todo', label: '本系统未监测', value: '—', note: '本系统只读取上游结果，不推断采集运行状态' },
    { name: '真伪模型判定', where: 'classification.parquet', ...veracity, value: volume('veracity'), note: '已更新数据' },
    { name: '新闻样本入库', where: 'domestic / overseas', ...mysql,
      value: counts('domestic') == null || counts('overseas') == null ? '—' : `${data.value?.direct ? '约 ' : ''}${formatVolume(counts('domestic')! + counts('overseas')!)}`, note: '国内、国外新闻表' },
    { name: '天级声量统计', where: 'public_opinion_daily_count', ...mysql, value: volume('daily_count'), note: '声量表记录行数' },
    { name: '声量预警预测', where: 'public_opinion_flu_warning', ...mysql, value: volume('warning'), note: '读取预警表结果，本系统不运行预测模型' },
  ]
})
const RESULT: Record<string, string> = { success: '成功', failed: '失败', skipped: '跳过', running: '运行中' }

const dailyOption = computed<EChartsOption>(() => ({
  grid: { left: 8, right: 8, top: 34, bottom: 4, containLabel: true },
  legend: { top: 0, left: 0 },
  tooltip: { trigger: 'axis' },
  xAxis: { type: 'category', data: daily.value.map((d) => d.d) },
  yAxis: { type: 'value' },
  series: [
    { name: '国内', type: 'bar', stack: 's', data: daily.value.map((d) => d.dom), itemStyle: { color: '#2B3A8C' }, barMaxWidth: 8 },
    { name: '国外', type: 'bar', stack: 's', data: daily.value.map((d) => d.ovs), itemStyle: { color: '#9EA8D2', borderRadius: [2, 2, 0, 0] }, barMaxWidth: 8 },
  ],
}))

const srcScope = ref<'domestic' | 'overseas'>('domestic')
const sources = computed(() => {
  const list = data.value?.sources[srcScope.value] ?? []
  const max = Math.max(...list.map((s) => s.n), 1)
  return list.map((s) => ({ ...s, w: (s.n / max) * 100 }))
})
const coverage = computed(() => (srcScope.value === 'domestic'
  ? data.value?.provinces ?? [] : data.value?.countries ?? []))

/* ---------- 字典管理 ---------- */
const dictTab = ref<'pathogen' | 'country' | 'symptom'>('pathogen')
const CATEGORY: Record<string, string> = { respiratory: '呼吸道', vector_borne: '虫媒', enteric: '肠道', other: '其他' }
const KIND: Record<string, string> = { pathogen: '病原词', country: '国家', province: '省份' }
const pending = computed(() => dictionary.value?.pending ?? [])
const symptoms = computed(() => dictionary.value?.symptoms.map((row) => ({ ...row, aliases: row.aliases.join('、') })) ?? [])
</script>

<template>
  <div class="page">
    <header class="page-h">
      <div>
        <h1>数据接入</h1>
        <p>更新时间 {{ formatDateTime(data?.snapshot_at) }}</p>
        <p v-if="error">加载失败：{{ error }}</p>
      </div>
      <div class="tabs">
        <button :class="{ on: tab === 'status' }" @click="tab = 'status'">接入状态</button>
        <button :class="{ on: tab === 'dict' }" @click="tab = 'dict'">字典管理<em class="num">{{ dictionary?.pending_total ?? '—' }}</em></button>
      </div>
    </header>

    <template v-if="tab === 'status'">
      <section class="flow" aria-label="数据链路">
        <template v-for="(n, i) in nodes" :key="n.name">
          <div class="node" :class="n.status">
            <div class="node-top"><span class="step num">{{ i + 1 }}</span><span class="st">{{ n.label }}</span></div>
            <b>{{ n.name }}</b>
            <div class="node-v num">{{ n.value }}</div>
          </div>
          <div v-if="i < nodes.length - 1" class="arrow" :class="{ broken: nodes[i + 1].status === 'todo' }"><i></i></div>
        </template>
      </section>

      <section class="tables">
        <div v-for="t in tables" :key="t.table" class="tcard" :class="t.status">
          <div class="t-h"><b>{{ t.name }}</b><span class="dot"></span></div>
          <div class="t-v num">{{ t.estimated && t.rows != null ? '约 ' : '' }}{{ t.rows?.toLocaleString('en-US') ?? '—' }}<small>{{ t.key === 'veracity' ? '条样本' : '行' }}</small></div>
          <div class="t-meta">更新时间 {{ formatDateTime(t.updated_at) }}</div>
        </div>
      </section>

      <div class="grid2">
        <ChartCard title="新闻发布日期分布" subtitle="截至最新新闻日期的近 120 天" source="real"
          :loading="loading" :error="error" :empty="!daily.length" empty-text="暂无新闻监控快照，等待成功同步" @retry="reload">
          <EChart :option="dailyOption" height="240px" />
        </ChartCard>
        <ChartCard title="来源与覆盖" subtitle="近 120 天新闻，来源前八位" source="real"
          :loading="loading" :error="error" :empty="!sources.length" empty-text="暂无来源监控快照" @retry="reload">
          <template #actions>
            <div class="seg">
              <button :class="{ on: srcScope === 'domestic' }" @click="srcScope = 'domestic'">国内</button>
              <button :class="{ on: srcScope === 'overseas' }" @click="srcScope = 'overseas'">国外</button>
            </div>
          </template>
          <div class="src-wrap">
            <ul class="src">
              <li v-for="s in sources" :key="s.name"><span class="nm">{{ s.name }}</span><span class="bar"><i :style="{ width: s.w + '%' }"></i></span><span class="num">{{ s.n.toLocaleString('en-US') }}</span></li>
            </ul>
            <div class="cov">
              <h4>{{ srcScope === 'domestic' ? `覆盖 ${coverage.length} 个省级地区` : `覆盖 ${coverage.length} 个国家` }}</h4>
              <div class="cov-tags">
                <span v-for="c in coverage.slice(0, 24)" :key="c.name" :style="{ opacity: 0.45 + 0.55 * Math.min(1, c.n / coverage[0].n * 3) }">{{ c.name }}<em class="num">{{ formatVolume(c.n) }}</em></span>
              </div>
            </div>
          </div>
        </ChartCard>
      </div>

      <ChartCard title="同步记录" source="real" :loading="loading" :error="error"
        :empty="!data?.logs.length" empty-text="暂无同步记录" @retry="reload">
        <div class="task-statuses">
          <div v-for="task in (['veracity', 'mysql'] as const)" :key="task" class="task-status">
            <b>{{ task === 'veracity' ? '真伪 Parquet' : 'MySQL 统计' }}</b>
            <span>{{ data?.tasks[task].label ?? '等待同步' }}</span>
            <span>{{ formatDateTime(data?.tasks[task].updated_at) }}</span>
            <span v-if="data?.tasks[task].message" class="task-error">{{ data.tasks[task].message }}</span>
          </div>
        </div>
        <el-table :data="data?.logs ?? []" size="small" class="log">
          <el-table-column label="任务" width="120"><template #default="{ row }">{{ row.task === 'mysql' ? 'MySQL 统计' : '真伪 Parquet' }}</template></el-table-column>
          <el-table-column label="开始时间" width="180"><template #default="{ row }">{{ formatDateTime(row.started_at) }}</template></el-table-column>
          <el-table-column label="结束时间" width="180"><template #default="{ row }">{{ formatDateTime(row.finished_at) }}</template></el-table-column>
          <el-table-column label="结果" width="90">
            <template #default="{ row }"><span class="res" :class="row.status">{{ row.status === 'running' && row.message ? '待确认' : RESULT[row.status] ?? row.status }}</span></template>
          </el-table-column>
          <el-table-column prop="rows" label="汇总样本" />
          <el-table-column prop="days_written" label="完成天数" />
          <el-table-column prop="days_pending" label="待处理天数" />
          <el-table-column prop="message" label="说明" min-width="160" />
        </el-table>
      </ChartCard>
    </template>

    <template v-else>
      <div class="dict-grid">
        <ChartCard :title="`待归并（${dictionary?.pending_total ?? '—'} 个词，共出现 ${dictionary?.pending_occurrences.toLocaleString('en-US') ?? '—'} 次）`"
          :subtitle="pendingNote" source="real" :has-data="!!dictionary"
          :loading="dictLoading" :error="dictError" @retry="reloadDict">
          <el-table :data="pending" size="small" height="560">
            <el-table-column prop="alias_raw" label="原词" min-width="150" />
            <el-table-column label="类型" width="70"><template #default="{ row }">{{ KIND[row.kind] }}</template></el-table-column>
            <el-table-column label="来源" width="70"><template #default="{ row }">{{ row.scope === 'domestic' ? '国内' : row.scope === 'overseas' ? '国外' : '国内外' }}</template></el-table-column>
            <el-table-column prop="count" label="出现次数" width="90" sortable />
            <el-table-column label="归入" width="170">
              <template #default>
                <el-select size="small" placeholder="只读" disabled>
                  <el-option v-for="p in dictionary?.pathogens ?? []" :key="p.code" :label="p.name_zh" :value="p.code" />
                </el-select>
              </template>
            </el-table-column>
            <el-table-column label="" width="150">
              <template #default>
                <el-button size="small" text disabled>确认归入</el-button>
                <el-button size="small" text disabled>忽略</el-button>
              </template>
            </el-table-column>
          </el-table>
        </ChartCard>

        <ChartCard title="字典" subtitle="系统实际字典，只读；症状为预留匹配规则" source="real"
          :loading="dictLoading" :error="dictError" @retry="reloadDict">
          <template #actions>
            <div class="seg">
              <button :class="{ on: dictTab === 'pathogen' }" @click="dictTab = 'pathogen'">病原</button>
              <button :class="{ on: dictTab === 'country' }" @click="dictTab = 'country'">国家</button>
              <button :class="{ on: dictTab === 'symptom' }" @click="dictTab = 'symptom'">症状</button>
            </div>
          </template>
          <el-table v-if="dictTab === 'pathogen'" :data="dictionary?.pathogens ?? []" size="small" height="520">
            <el-table-column label="颜色" width="56"><template #default="{ row }"><i class="sw" :style="{ background: row.color ?? '#9AA1AD' }"></i></template></el-table-column>
            <el-table-column prop="name_zh" label="名称" />
            <el-table-column prop="code" label="编码" />
            <el-table-column label="分类" width="70"><template #default="{ row }">{{ CATEGORY[row.category] }}</template></el-table-column>
            <el-table-column label="状态" width="70"><template #default="{ row }"><span class="res" :class="row.enabled ? 'success' : 'skipped'">{{ row.enabled ? '启用' : '停用' }}</span></template></el-table-column>
          </el-table>
          <el-table v-else-if="dictTab === 'country'" :data="dictionary?.countries ?? []" size="small" height="520">
            <el-table-column prop="name_zh" label="名称" />
            <el-table-column prop="iso3" label="ISO3" width="70" />
            <el-table-column prop="continent" label="大洲" width="80" />
            <el-table-column prop="name_en" label="英文名" />
          </el-table>
          <el-table v-else :data="symptoms" size="small" height="520">
            <el-table-column prop="name" label="症状" width="90" />
            <el-table-column prop="aliases" label="匹配词" />
          </el-table>
          <div class="dict-actions"><el-button size="small" disabled>新增{{ dictTab === 'pathogen' ? '病原' : dictTab === 'country' ? '国家别名' : '症状' }}</el-button></div>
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

.flow { display: flex; align-items: stretch; border: 1px solid var(--line); border-radius: var(--radius); padding: 18px 16px; }
.node { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 4px; padding: 0 6px; }
.node-top { display: flex; align-items: center; justify-content: space-between; }
.step { width: 22px; height: 22px; border-radius: 50%; border: 1px solid var(--ink); display: inline-flex; align-items: center; justify-content: center; font-size: 11px; }
.node.ok .step { background: var(--ink); color: #fff; }
.node.todo .step { border-style: dashed; color: var(--ink-3); border-color: var(--ink-3); }
.node.late .step { background: var(--watch); border-color: var(--watch); color: var(--ink); }
.st { font-size: 11px; padding: 0 6px; border-radius: 4px; line-height: 18px; }
.ok .st { color: var(--real-fg); background: var(--real-bg); }
.late .st { color: var(--mock-fg); background: var(--mock-bg); }
.todo .st { color: var(--ink-3); background: var(--track); }
.node b { font-size: 14px; margin-top: 6px; }
.node code, .tcard code { font-family: inherit; font-size: 11px; color: var(--ink-3); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.node-v { font-size: 24px; font-weight: 300; margin-top: 4px; }
.node.todo .node-v { color: var(--ink-3); }
.node small { font-size: 11.5px; color: var(--ink-2); }
.arrow { width: 36px; display: flex; align-items: center; }
.arrow i { flex: 1; height: 1px; background: var(--ink); position: relative; }
.arrow i::after { content: ''; position: absolute; right: -1px; top: -3px; border: 3.5px solid transparent; border-left: 6px solid var(--ink); }
.arrow.broken i { background: repeating-linear-gradient(90deg, var(--ink-3) 0 4px, transparent 4px 7px); }
.arrow.broken i::after { border-left-color: var(--ink-3); }

.tables { display: grid; grid-template-columns: repeat(5, 1fr); gap: var(--gap); }
.tcard { border: 1px solid var(--line); border-radius: var(--radius); padding: 12px 14px; display: flex; flex-direction: column; gap: 3px; min-width: 0; }
.tcard.todo { border-style: dashed; }
.t-h { display: flex; align-items: center; justify-content: space-between; font-size: 13px; }
.dot { width: 8px; height: 8px; border-radius: 50%; background: var(--real-fg); }
.late .dot { background: var(--watch); }
.todo .dot { background: var(--line); border: 1px solid var(--ink-3); }
.t-v { font-size: 26px; font-weight: 300; margin-top: 6px; }
.t-v small { font-size: 12px; color: var(--ink-3); margin-left: 4px; }
.t-meta { display: flex; flex-wrap: wrap; gap: 4px 10px; font-size: 11.5px; color: var(--ink-2); }
.t-meta .st { margin-left: auto; }

.grid2 { display: grid; grid-template-columns: 1.3fr 1fr; gap: var(--gap); }
.seg { display: flex; border: 1px solid var(--line); border-radius: 6px; overflow: hidden; }
.seg button { border: none; background: var(--bg); padding: 3px 10px; font-size: 12px; color: var(--ink-2); cursor: pointer; }
.seg button.on { background: var(--ink); color: #fff; }
.src-wrap { display: grid; grid-template-columns: 1fr 1fr; gap: 18px; }
.src { list-style: none; margin: 0; padding: 0; }
.src li { display: grid; grid-template-columns: 90px 1fr 52px; gap: 8px; align-items: center; font-size: 12px; padding: 4px 0; }
.src .nm { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.src .bar { height: 6px; background: var(--track); border-radius: 3px; overflow: hidden; }
.src .bar i { display: block; height: 100%; background: var(--primary); border-radius: 3px; }
.src .num { text-align: right; }
.cov h4 { margin: 2px 0 8px; font-size: 12px; font-weight: 600; }
.cov-tags { display: flex; flex-wrap: wrap; gap: 4px; }
.cov-tags span { font-size: 11.5px; background: var(--track); border-radius: 4px; padding: 2px 6px; }
.cov-tags em { font-style: normal; color: var(--ink-3); margin-left: 4px; }
.task-statuses { display: grid; gap: 8px; margin-bottom: 12px; }
.task-status { display: flex; flex-wrap: wrap; gap: 6px 16px; font-size: 12px; color: var(--ink-2); }
.task-error { color: var(--alert); }
.res { font-size: 11px; padding: 0 6px; border-radius: 4px; }
.res.success { color: var(--real-fg); background: var(--real-bg); }
.res.failed { color: #fff; background: var(--alert); }
.res.skipped { color: var(--ink-2); background: var(--track); }
.dict-grid { display: grid; grid-template-columns: 1.25fr 1fr; gap: var(--gap); }
.sw { display: inline-block; width: 12px; height: 12px; border-radius: 3px; }
.dict-actions { margin-top: 10px; display: flex; justify-content: flex-end; }
</style>
