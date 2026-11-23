<script setup lang="ts">
import { ElMessage } from 'element-plus'
import { computed, onBeforeUnmount, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ORIGIN_NAME, REPORTS, SCHEDULES, STATUS_NAME, TYPE_NAME, type Report, type ReportType } from '@/mock/reports'
import { STAGES } from '@/mock/agent'
import { useMetaStore } from '@/stores/meta'

const route = useRoute()
const router = useRouter()
const meta = useMetaStore()
const tab = ref<'list' | 'schedule'>('list')
const reports = ref<Report[]>([...REPORTS])
const schedules = ref([...SCHEDULES])

const f = reactive({ type: '' as '' | ReportType, status: '', origin: '', q: '' })
const shown = computed(() => reports.value.filter((r) =>
  (!f.type || r.type === f.type) && (!f.status || r.status === f.status) && (!f.origin || r.origin === f.origin) &&
  (!f.q || r.title.includes(f.q) || r.summary.includes(f.q))))
const pendingReview = computed(() => reports.value.filter((r) => r.status === 'success' && !r.reviewed).length)

const RISK_COLOR: Record<string, string> = { 常态: '#8A93A3', 关注: '#fab219', 预警: '#E5484D', 高: '#E5484D' }
function open(r: Report) { if (r.status === 'success') router.push({ path: `/reports/${r.id}`, query: route.query }) }

/* ---------- 立即生成 ---------- */
const dlg = ref(false)
const form = reactive({ type: 'situation' as ReportType, period: ['2026-09-05', '2026-09-11'] as [string, string], pathogens: [] as string[], country: '' })
const gen = reactive({ running: false, stage: -1 })
let timers: number[] = []
function submit() {
  gen.running = true
  gen.stage = 0
  STAGES.forEach((_, i) => timers.push(window.setTimeout(() => { gen.stage = i + 1 }, 900 * (i + 1))))
  timers.push(window.setTimeout(() => {
    const names = form.pathogens.map((c) => meta.pathogenByCode(c)?.name_zh ?? c)
    const region = form.country ? meta.countryByIso(form.country)?.name_zh ?? form.country : '全球'
    reports.value.unshift({
      id: 'r12', title: `${region}${names.length ? names.join('、') : ''}${TYPE_NAME[form.type]}（${form.period[0]} 至 ${form.period[1]}）`,
      type: form.type, period: form.period, pathogens: names, region, status: 'success', origin: 'manual', created: '刚刚', risk: '关注',
      summary: '已按所选参数生成，待专家复核。', reviewed: false, run_id: 'wf-new', duration_s: 5, tokens: 16880,
    })
    gen.running = false
    gen.stage = -1
    dlg.value = false
    ElMessage.success('报告已生成，待复核')
  }, 900 * (STAGES.length + 1)))
}
onBeforeUnmount(() => timers.forEach(clearTimeout))

function retry(r: Report) {
  r.status = 'running'
  timers.push(window.setTimeout(() => { r.status = 'success'; r.risk = '关注'; r.summary = '巴西基孔肯雅热与登革热通报同步增加，多地开展灭蚊作业。'; r.error = undefined }, 2500))
}
function toggle(s: (typeof SCHEDULES)[number]) {
  ElMessage.success(`${s.name}已${s.enabled ? '启用' : '停用'}`)
  s.next = s.enabled ? '下一个周期' : '已停用'
}
</script>

<template>
  <div class="page">
    <header class="page-h">
      <div>
        <h1>报告中心</h1>
        <p>定时生成的态势分析与策略应对报告，由 Dify 工作流输出，专家复核后下发</p>
      </div>
      <div class="h-right">
        <div class="tabs">
          <button :class="{ on: tab === 'list' }" @click="tab = 'list'">报告<em v-if="pendingReview" class="num">{{ pendingReview }} 待复核</em></button>
          <button :class="{ on: tab === 'schedule' }" @click="tab = 'schedule'">定时任务</button>
        </div>
        <button class="primary" @click="dlg = true">立即生成报告</button>
      </div>
    </header>

    <template v-if="tab === 'list'">
      <div class="filters">
        <el-input v-model="f.q" placeholder="搜索标题或摘要" clearable style="width: 220px" />
        <el-select v-model="f.type" placeholder="全部类型" clearable style="width: 140px"><el-option v-for="(n, k) in TYPE_NAME" :key="k" :label="n" :value="k" /></el-select>
        <el-select v-model="f.status" placeholder="全部状态" clearable style="width: 120px"><el-option v-for="(n, k) in STATUS_NAME" :key="k" :label="n" :value="k" /></el-select>
        <el-select v-model="f.origin" placeholder="全部来源" clearable style="width: 120px"><el-option v-for="(n, k) in ORIGIN_NAME" :key="k" :label="n" :value="k" /></el-select>
        <span class="count">{{ shown.length }} 份</span>
      </div>

      <ul class="list">
        <li v-for="r in shown" :key="r.id" class="row" :class="[r.status, { clickable: r.status === 'success' }]" @click="open(r)">
          <div class="risk" :style="{ background: r.risk ? RISK_COLOR[r.risk] : 'var(--line)' }" :title="r.risk ?? ''"></div>
          <div class="main">
            <div class="t">
              <span class="type">{{ TYPE_NAME[r.type] }}</span>
              <b>{{ r.title }}</b>
            </div>
            <p v-if="r.status === 'success'">{{ r.summary }}</p>
            <p v-else-if="r.status === 'failed'" class="err">{{ r.error }}</p>
            <p v-else class="run">正在生成，Dify 工作流执行中…</p>
            <div class="meta">
              <span>{{ r.region }}</span>
              <span v-if="r.pathogens.length">{{ r.pathogens.join('、') }}</span>
              <span class="num">{{ r.period[0] }} 至 {{ r.period[1] }}</span>
              <span>{{ ORIGIN_NAME[r.origin] }}生成于 {{ r.created }}</span>
            </div>
          </div>
          <div class="side">
            <span class="st" :class="r.status">{{ STATUS_NAME[r.status] }}</span>
            <span v-if="r.status === 'success'" class="rv" :class="{ ok: r.reviewed }">{{ r.reviewed ? `已复核 · ${r.reviewer}` : '待复核' }}</span>
            <el-button v-if="r.status === 'failed'" size="small" @click.stop="retry(r)">重试</el-button>
          </div>
        </li>
      </ul>
    </template>

    <template v-else>
      <el-table :data="schedules" class="sched">
        <el-table-column label="启用" width="70">
          <template #default="{ row }"><el-switch v-model="row.enabled" size="small" @change="toggle(row)" /></template>
        </el-table-column>
        <el-table-column prop="name" label="任务" min-width="180" />
        <el-table-column label="报告类型" width="120"><template #default="{ row }">{{ TYPE_NAME[row.type as ReportType] }}</template></el-table-column>
        <el-table-column prop="cron" label="执行时间" width="140" />
        <el-table-column prop="params" label="参数" min-width="260" />
        <el-table-column label="上次运行" width="190">
          <template #default="{ row }">
            <span v-if="row.last" class="st" :class="row.last">{{ STATUS_NAME[row.last as 'success'] }}</span>
            <span class="num last">{{ row.lastAt ?? '—' }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="next" label="下次运行" width="150" />
        <el-table-column label="" width="120">
          <template #default><el-button size="small" text @click="ElMessage.info('原型：打开编辑表单')">编辑</el-button><el-button size="small" text @click="ElMessage.success('已触发一次运行')">运行</el-button></template>
        </el-table-column>
      </el-table>
      <p class="hint">停机错过的任务会在恢复后 1 小时内补跑一次；周期以“今天”和“数据截至日”中较早的一天为基准推算。</p>
    </template>

    <el-dialog v-model="dlg" title="生成报告" width="520px" :close-on-click-modal="!gen.running" :show-close="!gen.running">
      <el-form v-if="!gen.running" label-width="84px" label-position="left">
        <el-form-item label="报告类型">
          <el-radio-group v-model="form.type"><el-radio-button v-for="(n, k) in TYPE_NAME" :key="k" :value="k">{{ n }}</el-radio-button></el-radio-group>
        </el-form-item>
        <el-form-item label="统计周期"><el-date-picker v-model="form.period" type="daterange" value-format="YYYY-MM-DD" range-separator="至" /></el-form-item>
        <el-form-item label="病原">
          <el-select v-model="form.pathogens" multiple collapse-tags placeholder="全部病原" style="width: 100%">
            <el-option v-for="p in meta.pathogens" :key="p.code" :label="p.name_zh" :value="p.code" />
          </el-select>
        </el-form-item>
        <el-form-item label="国家/地区">
          <el-select v-model="form.country" filterable clearable placeholder="全球" style="width: 100%">
            <el-option v-for="c in meta.countries.filter((c) => c.volume > 0)" :key="c.iso3" :label="c.name_zh" :value="c.iso3" />
          </el-select>
        </el-form-item>
      </el-form>
      <ol v-else class="gen">
        <li v-for="(s, i) in STAGES" :key="s.key" :class="{ done: gen.stage > i, run: gen.stage === i }">
          <span class="n num">{{ String(i + 1).padStart(2, '0') }}</span><b>{{ s.name }}</b><small>{{ gen.stage > i ? '完成' : gen.stage === i ? '进行中' : '' }}</small>
        </li>
      </ol>
      <template #footer>
        <el-button v-if="!gen.running" @click="dlg = false">取消</el-button>
        <el-button v-if="!gen.running" type="primary" @click="submit">开始生成</el-button>
        <span v-else class="gen-hint">Dify 工作流执行中，关闭窗口不影响生成</span>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.page { padding: 18px 20px 28px; display: flex; flex-direction: column; gap: var(--gap); min-width: 1280px; max-width: 1360px; margin: 0 auto; }
.page-h { display: flex; align-items: flex-end; justify-content: space-between; margin-bottom: 4px; }
.page-h h1 { margin: 0; font-size: 20px; font-weight: 600; }
.page-h p { margin: 4px 0 0; color: var(--ink-2); font-size: 12.5px; }
.h-right { display: flex; align-items: flex-end; gap: 16px; }
.tabs { display: flex; gap: 2px; border-bottom: 1px solid var(--line); }
.tabs button { border: none; background: none; padding: 6px 14px; font-size: 13px; color: var(--ink-2); cursor: pointer; display: flex; gap: 6px; align-items: center; }
.tabs button.on { color: var(--ink); font-weight: 600; box-shadow: inset 0 -2px 0 var(--ink); }
.tabs em { font-style: normal; font-size: 11px; color: var(--mock-fg); background: var(--mock-bg); border-radius: 4px; padding: 0 6px; }
.primary { height: 32px; padding: 0 14px; border-radius: 6px; border: 1px solid var(--ink); background: var(--ink); color: #fff; cursor: pointer; }
.filters { display: flex; gap: 8px; align-items: center; }
.count { margin-left: auto; font-size: 12px; color: var(--ink-3); }
.list { list-style: none; margin: 0; padding: 0; border: 1px solid var(--line); border-radius: var(--radius); }
.row { display: grid; grid-template-columns: 4px 1fr 180px; gap: 16px; padding: 14px 18px 14px 0; border-top: 1px solid var(--line-soft); }
.row:first-child { border-top: none; }
.row.clickable { cursor: pointer; }
.row.clickable:hover { background: #FAFBFC; }
.risk { border-radius: 0 3px 3px 0; }
.t { display: flex; align-items: baseline; gap: 10px; }
.type { font-size: 11px; color: var(--ink-2); border: 1px solid var(--line); border-radius: 4px; padding: 0 6px; white-space: nowrap; }
.t b { font-size: 14.5px; font-weight: 600; }
.main p { margin: 5px 0; font-size: 13px; color: var(--ink-2); }
.main p.err { color: var(--alert); }
.main p.run { color: var(--ink-3); }
.meta { display: flex; gap: 14px; font-size: 11.5px; color: var(--ink-3); }
.side { display: flex; flex-direction: column; align-items: flex-end; gap: 6px; }
.st { font-size: 11px; padding: 0 6px; border-radius: 4px; line-height: 18px; }
.st.success { color: var(--real-fg); background: var(--real-bg); }
.st.failed { color: #fff; background: var(--alert); }
.st.running { color: var(--mock-fg); background: var(--mock-bg); }
.rv { font-size: 11.5px; color: var(--mock-fg); }
.rv.ok { color: var(--ink-3); }
.sched { border: 1px solid var(--line); border-radius: var(--radius); }
.last { margin-left: 6px; font-size: 12px; color: var(--ink-2); }
.hint { font-size: 12px; color: var(--ink-3); margin: 0; }
.gen { list-style: none; margin: 0; padding: 4px 0; }
.gen li { display: grid; grid-template-columns: 32px 1fr auto; gap: 10px; align-items: center; padding: 8px 0; color: var(--ink-3); }
.gen .n { width: 26px; height: 26px; border-radius: 50%; border: 1px solid var(--line); display: flex; align-items: center; justify-content: center; font-size: 11px; }
.gen li.run { color: var(--ink); } .gen li.run .n { border-color: var(--alert); color: var(--alert); }
.gen li.done { color: var(--ink); } .gen li.done .n { background: var(--ink); border-color: var(--ink); color: #fff; }
.gen small { font-size: 12px; color: var(--ink-3); }
.gen-hint { font-size: 12px; color: var(--ink-3); }
</style>
