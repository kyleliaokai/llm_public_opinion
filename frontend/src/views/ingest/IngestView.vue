<script setup lang="ts">
import type { EChartsOption } from 'echarts'
import { ElMessage } from 'element-plus'
import { computed, ref } from 'vue'
import EChart from '@/components/charts/EChart.vue'
import ChartCard from '@/components/common/ChartCard.vue'
import snap from '@/mock/snapshot/ingest.json'
import pendingSnap from '@/mock/snapshot/pending.json'
import symSnap from '@/mock/snapshot/symptoms.json'
import { useMetaStore } from '@/stores/meta'
import { daysBetween } from '@/utils/date'
import { formatVolume } from '@/utils/format'

const meta = useMetaStore()
const tab = ref<'status' | 'dict'>('status')
const TODAY = '2026-11-23'
const stale = daysBetween(snap.as_of, TODAY)

type Status = 'ok' | 'late' | 'todo'
const STATUS_LABEL: Record<Status, string> = { ok: '正常', late: `已 ${stale} 天未更新`, todo: '待接入' }

const nodes: { name: string; where: string; status: Status; value: string; note: string }[] = [
  { name: '原始舆情采集', where: 'Kafka · 新闻 / 社交 / 搜索', status: 'ok', value: '多源', note: '按病种关键词爬取' },
  { name: '真伪模型判定', where: '服务器本地 Parquet', status: 'todo', value: '—', note: '结果尚未入库，见建议表结构' },
  { name: '判真样本入库', where: 'public_opinion_domestic / overseas', status: stale > 3 ? 'late' : 'ok',
    value: formatVolume(snap.totals.domestic.rows + snap.totals.overseas.rows), note: '国内每天 100 条，国外每天 10 条' },
  { name: '天级声量统计', where: 'public_opinion_daily_count', status: snap.daily_count_rows ? 'ok' : 'todo',
    value: String(snap.daily_count_rows), note: '空表，全球态势暂用模拟声量' },
  { name: '声量预警预测', where: 'public_opinion_flu_warning', status: snap.daily_count_rows ? 'ok' : 'todo', value: '1–4 周',
    note: '以天级声量为输入，当前基于模拟声量运行' },
]

const tables = [
  { name: '国内判真样本', table: 'all_world_virus_prediction.public_opinion_domestic', rows: snap.totals.domestic.rows,
    latest: snap.totals.domestic.latest, days: snap.totals.domestic.days, status: (stale > 3 ? 'late' : 'ok') as Status },
  { name: '国外判真样本', table: 'all_world_virus_prediction.public_opinion_overseas', rows: snap.totals.overseas.rows,
    latest: snap.totals.overseas.latest, days: snap.totals.overseas.days, status: (stale > 3 ? 'late' : 'ok') as Status },
  { name: '天级声量', table: 'all_world_virus_prediction.public_opinion_daily_count', rows: snap.daily_count_rows,
    latest: null, days: 0, status: 'todo' as Status },
  { name: '预警预测', table: 'global_chinese_public_opinion.public_opinion_flu_warning', rows: snap.warning_rows,
    latest: '2026-W43', days: 169, status: 'ok' as Status },
  { name: '真伪统计（建议新建）', table: 'public_opinion_veracity_daily / _sample', rows: 0, latest: null, days: 0, status: 'todo' as Status },
]

const dailyOption = computed<EChartsOption>(() => ({
  grid: { left: 8, right: 8, top: 34, bottom: 4, containLabel: true },
  legend: { top: 0, left: 0 },
  tooltip: { trigger: 'axis' },
  xAxis: { type: 'category', data: snap.daily.map((d) => d.d.slice(5)) },
  yAxis: { type: 'value' },
  series: [
    { name: '国内', type: 'bar', stack: 's', data: snap.daily.map((d) => d.dom), itemStyle: { color: '#2B3A8C' }, barMaxWidth: 8 },
    { name: '国外', type: 'bar', stack: 's', data: snap.daily.map((d) => d.ovs), itemStyle: { color: '#9EA8D2', borderRadius: [2, 2, 0, 0] }, barMaxWidth: 8 },
  ],
}))

const srcScope = ref<'domestic' | 'overseas'>('domestic')
const sources = computed(() => {
  const list = snap.sources[srcScope.value]
  const max = Math.max(...list.map((s) => s.n), 1)
  return list.map((s) => ({ ...s, w: (s.n / max) * 100 }))
})
const coverage = computed(() => (srcScope.value === 'domestic'
  ? snap.provinces.map((p) => ({ name: p.name ?? '未知', n: p.n }))
  : snap.countries.map((c) => ({ name: c.name ?? '未知', n: c.n }))))

/* ---------- 字典管理 ---------- */
const dictTab = ref<'pathogen' | 'country' | 'symptom'>('pathogen')
const CATEGORY: Record<string, string> = { respiratory: '呼吸道', vector_borne: '虫媒', enteric: '肠道', other: '其他' }
const KIND: Record<string, string> = { pathogen: '病原词', country: '国家', province: '省份' }
const pending = ref(pendingSnap.map((p) => ({ ...p, target: '' })))
const pendingTotal = computed(() => pending.value.reduce((s, p) => s + p.count, 0))
function assign(row: { alias_raw: string; target: string }) {
  if (!row.target) return ElMessage.warning('请先选择要归入的病原')
  ElMessage.success(`已将「${row.alias_raw}」归入 ${meta.pathogenByCode(row.target)?.name_zh ?? row.target}，下次同步生效`)
  pending.value = pending.value.filter((p) => p !== row)
}
function ignore(row: { alias_raw: string }) {
  ElMessage.info(`已忽略「${row.alias_raw}」`)
  pending.value = pending.value.filter((p) => p !== row)
}
const symptoms = symSnap.symptoms.map((s, i) => ({ name: s, aliases: ['发热、发烧、高烧', '咳嗽', '咽痛、嗓子疼、喉咙痛', '皮疹、红疹、出疹', '关节痛、关节疼', '肌肉痛、肌肉酸痛、浑身酸痛', '腹泻、拉肚子', '呕吐', '乏力、疲劳', '呼吸困难、气促'][i] }))
</script>

<template>
  <div class="page">
    <header class="page-h">
      <div>
        <h1>数据接入</h1>
        <p>四张入库表与真伪流程的接入状态，数据截至 {{ snap.as_of }}</p>
      </div>
      <div class="tabs">
        <button :class="{ on: tab === 'status' }" @click="tab = 'status'">接入状态</button>
        <button :class="{ on: tab === 'dict' }" @click="tab = 'dict'">字典管理<em class="num">{{ pending.length }}</em></button>
      </div>
    </header>

    <template v-if="tab === 'status'">
      <section class="flow" aria-label="数据链路">
        <template v-for="(n, i) in nodes" :key="n.name">
          <div class="node" :class="n.status">
            <div class="node-top"><span class="step num">{{ i + 1 }}</span><span class="st">{{ STATUS_LABEL[n.status] }}</span></div>
            <b>{{ n.name }}</b>
            <code>{{ n.where }}</code>
            <div class="node-v num">{{ n.value }}</div>
            <small>{{ n.note }}</small>
          </div>
          <div v-if="i < nodes.length - 1" class="arrow" :class="{ broken: nodes[i + 1].status === 'todo' }"><i></i></div>
        </template>
      </section>

      <section class="tables">
        <div v-for="t in tables" :key="t.table" class="tcard" :class="t.status">
          <div class="t-h"><b>{{ t.name }}</b><span class="dot"></span></div>
          <code>{{ t.table }}</code>
          <div class="t-v num">{{ t.rows.toLocaleString('en-US') }}<small>行</small></div>
          <div class="t-meta">
            <span>最新 {{ t.latest ?? '—' }}</span>
            <span v-if="t.days">覆盖 {{ t.days }} {{ t.table.includes('warning') ? '周' : '天' }}</span>
            <span class="st">{{ STATUS_LABEL[t.status] }}</span>
          </div>
        </div>
      </section>

      <div class="grid2">
        <ChartCard title="每日入库量" subtitle="近 120 天，判真样本条数" source="real">
          <EChart :option="dailyOption" height="240px" />
        </ChartCard>
        <ChartCard title="来源与覆盖" source="real">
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

      <ChartCard title="同步记录" subtitle="本地缓存从数据库只读同步，每小时一次" source="real">
        <el-table :data="snap.logs" size="small" class="log">
          <el-table-column prop="started_at" label="开始时间" width="180" />
          <el-table-column prop="finished_at" label="结束时间" width="180" />
          <el-table-column label="结果" width="90">
            <template #default="{ row }"><span class="res" :class="row.status">{{ row.status === 'success' ? '成功' : row.status === 'skipped' ? '跳过' : '失败' }}</span></template>
          </el-table-column>
          <el-table-column prop="rows_domestic" label="国内" />
          <el-table-column prop="rows_overseas" label="国外" />
          <el-table-column prop="rows_warning" label="预警" />
          <el-table-column prop="unmatched" label="待归并词" />
          <el-table-column prop="skipped" label="跳过行" />
          <el-table-column prop="error" label="错误" min-width="160" />
        </el-table>
      </ChartCard>
    </template>

    <template v-else>
      <div class="dict-grid">
        <ChartCard :title="`待归并（${pending.length} 个词，共出现 ${pendingTotal.toLocaleString('en-US')} 次）`" subtitle="同步时遇到字典里没有的关键词和地名，在这里决定归到哪里" source="real">
          <el-table :data="pending" size="small" height="560">
            <el-table-column prop="alias_raw" label="原词" min-width="150" />
            <el-table-column label="类型" width="70"><template #default="{ row }">{{ KIND[row.kind] }}</template></el-table-column>
            <el-table-column label="来源" width="70"><template #default="{ row }">{{ row.scope === 'domestic' ? '国内' : row.scope === 'overseas' ? '国外' : '国内外' }}</template></el-table-column>
            <el-table-column prop="count" label="出现次数" width="90" sortable />
            <el-table-column label="归入" width="170">
              <template #default="{ row }">
                <el-select v-model="row.target" size="small" filterable placeholder="选择病原" :disabled="row.kind !== 'pathogen'">
                  <el-option v-for="p in meta.pathogens" :key="p.code" :label="p.name_zh" :value="p.code" />
                </el-select>
              </template>
            </el-table-column>
            <el-table-column label="" width="150">
              <template #default="{ row }">
                <el-button size="small" text @click="assign(row)">确认归入</el-button>
                <el-button size="small" text @click="ignore(row)">忽略</el-button>
              </template>
            </el-table-column>
          </el-table>
        </ChartCard>

        <ChartCard title="字典" subtitle="下拉框和图表的选项都来自这里，修改后无需改代码">
          <template #actions>
            <div class="seg">
              <button :class="{ on: dictTab === 'pathogen' }" @click="dictTab = 'pathogen'">病原</button>
              <button :class="{ on: dictTab === 'country' }" @click="dictTab = 'country'">国家</button>
              <button :class="{ on: dictTab === 'symptom' }" @click="dictTab = 'symptom'">症状</button>
            </div>
          </template>
          <el-table v-if="dictTab === 'pathogen'" :data="meta.pathogens" size="small" height="520">
            <el-table-column label="颜色" width="56"><template #default="{ row }"><i class="sw" :style="{ background: row.color ?? '#9AA1AD' }"></i></template></el-table-column>
            <el-table-column prop="name_zh" label="名称" />
            <el-table-column prop="code" label="编码" />
            <el-table-column label="分类" width="70"><template #default="{ row }">{{ CATEGORY[row.category] }}</template></el-table-column>
            <el-table-column label="状态" width="70"><template #default><span class="res success">启用</span></template></el-table-column>
          </el-table>
          <el-table v-else-if="dictTab === 'country'" :data="meta.countries.filter((c) => c.volume > 0).sort((a, b) => b.volume - a.volume)" size="small" height="520">
            <el-table-column prop="name_zh" label="名称" />
            <el-table-column prop="iso3" label="ISO3" width="70" />
            <el-table-column prop="continent" label="大洲" width="80" />
            <el-table-column prop="name_en" label="英文名" />
          </el-table>
          <el-table v-else :data="symptoms" size="small" height="520">
            <el-table-column prop="name" label="症状" width="90" />
            <el-table-column prop="aliases" label="匹配词" />
          </el-table>
          <div class="dict-actions"><el-button size="small" @click="ElMessage.info('原型：打开新增表单')">新增{{ dictTab === 'pathogen' ? '病原' : dictTab === 'country' ? '国家别名' : '症状' }}</el-button></div>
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
.res { font-size: 11px; padding: 0 6px; border-radius: 4px; }
.res.success { color: var(--real-fg); background: var(--real-bg); }
.res.failed { color: #fff; background: var(--alert); }
.res.skipped { color: var(--ink-2); background: var(--track); }
.dict-grid { display: grid; grid-template-columns: 1.25fr 1fr; gap: var(--gap); }
.sw { display: inline-block; width: 12px; height: 12px; border-radius: 3px; }
.dict-actions { margin-top: 10px; display: flex; justify-content: flex-end; }
</style>
