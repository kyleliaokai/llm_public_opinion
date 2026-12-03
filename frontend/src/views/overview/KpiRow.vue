<script setup lang="ts">
import { getKpis } from '@/api/endpoints'
import type { Kpi, OverviewWarning } from '@/api/types'
import Sparkline from '@/components/charts/Sparkline.vue'
import SourceBadge from '@/components/common/SourceBadge.vue'
import { useAsync } from '@/composables/useAsync'
import { useFiltersStore } from '@/stores/filters'
import { formatPct, formatVolume } from '@/utils/format'

const filters = useFiltersStore()
const { data, loading, error } = useAsync((signal) => getKpis(filters.params(), signal), () => filters.params(),
  { datasets: ['daily_count'] }, { debounceMs: 150 })

const SPARK: Record<Kpi['key'], string> = { volume: '#0E1726', countries: '#2B3A8C', pathogens: '#2B3A8C', alarms: '#E5484D' }

function change(k: Kpi): string {
  if (k.change === null) return '—'
  if (k.change_kind === 'pct') return formatPct(k.change)
  return k.change > 0 ? `+${k.change}` : k.change < 0 ? `−${Math.abs(k.change)}` : '持平'
}
const value = (k: Kpi) => (k.key === 'volume' ? formatVolume(k.value) : String(k.value))
function warningTitle(warning: OverviewWarning) {
  const [year, month, day] = warning.date.split('-')
  const place = [warning.country_name, warning.province_name].filter(Boolean).join(' · ')
  return `预警｜${place} · ${warning.keyword}｜${year}年${Number(month)}月${Number(day)}日`
}
function warningLink(warning: OverviewWarning) {
  return { path: '/warning', query: { ...filters.params(), country: warning.country || undefined,
    province: warning.province || undefined, keyword: warning.keyword } }
}
</script>

<template>
  <div class="kpi-row">
    <template v-if="error && !data">
      <div class="kpi-card err">加载失败：{{ error }}</div>
    </template>
    <template v-else-if="data">
      <div v-if="error" class="kpi-card err">更新失败，保留上次结果：{{ error }}</div>
      <div v-for="k in data" :key="k.key" class="kpi-card" :class="{ dim: loading, 'has-warning': k.key === 'alarms' && !!k.warnings?.length }">
        <div class="kl"><span>{{ k.key === 'alarms' ? '预警' : k.label }}</span><SourceBadge v-if="k.key !== 'alarms'" :source="k.source" /></div>
        <template v-if="k.key === 'alarms'">
          <template v-if="k.warnings?.length">
            <div class="kv num warning-count">{{ k.warnings.length }}<small>项</small></div>
            <ul class="warning-list" aria-label="预警">
              <li v-for="warning in k.warnings" :key="warning.keyword">
                <router-link class="alarm" :to="warningLink(warning)">{{ warningTitle(warning) }}</router-link>
              </li>
            </ul>
          </template>
          <div v-else class="no-warning">暂无预警</div>
        </template>
        <template v-else>
          <div class="kv num">{{ value(k) }}<small>{{ k.key === 'volume' && k.value >= 1e4 ? '' : k.unit }}</small></div>
          <div class="kd num">较上期 {{ change(k) }}</div>
          <Sparkline class="sp" :values="k.spark" :color="SPARK[k.key]" />
        </template>
      </div>
    </template>
    <template v-else>
      <div v-for="i in 4" :key="i" class="kpi-card skeleton"></div>
    </template>
  </div>
</template>

<style scoped>
.kpi-row { display: grid; grid-template-columns: repeat(4, 1fr); gap: var(--gap); }
.kpi-card { position: relative; border: 1px solid var(--line); border-radius: var(--radius); padding: 12px 14px; min-height: 98px; transition: opacity .15s; }
.kpi-card.dim { opacity: .6; }
.kpi-card.skeleton { background: linear-gradient(90deg, var(--track), #fff, var(--track)); background-size: 200% 100%; animation: sh 1.2s infinite; }
@keyframes sh { to { background-position: -200% 0; } }
.kpi-card.err { grid-column: 1 / -1; color: var(--alert); display: flex; align-items: center; gap: 10px; }
.kl { display: flex; align-items: center; gap: 6px; font-size: 12px; color: var(--ink-2); }
.kv { font-size: 30px; font-weight: 300; letter-spacing: -.5px; margin-top: 2px; line-height: 1.2; }
.kv small { font-size: 12px; font-weight: 400; color: var(--ink-3); margin-left: 3px; }
.kd { font-size: 12px; color: var(--ink-2); margin-top: 2px; }
.has-warning { border-color: #F0A6AE; background: #FFF5F5; }
.has-warning .kl, .warning-count { color: #B42330; }
.warning-count small { color: inherit; }
.warning-list { list-style: none; margin: 6px 0 0; padding: 0; max-height: 112px; overflow-y: auto; }
.warning-list li + li { margin-top: 6px; }
.alarm { color: #B42330; font-size: 12px; font-weight: 600; line-height: 1.6; text-decoration: none; overflow-wrap: anywhere; }
.alarm:hover { text-decoration: underline; }
.no-warning { margin-top: 13px; font-size: 20px; color: var(--ink-2); }
.sp { position: absolute; right: 14px; bottom: 14px; }
</style>
