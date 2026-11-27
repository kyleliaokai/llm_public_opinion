<script setup lang="ts">
import { getKpis } from '@/api/endpoints'
import type { Kpi } from '@/api/types'
import Sparkline from '@/components/charts/Sparkline.vue'
import SourceBadge from '@/components/common/SourceBadge.vue'
import { useAsync } from '@/composables/useAsync'
import { useFiltersStore } from '@/stores/filters'
import { formatPct, formatVolume } from '@/utils/format'

const filters = useFiltersStore()
const { data, loading, error } = useAsync(() => getKpis(filters.params()), () => filters.params(), { datasets: ['daily_count'] })

const SPARK: Record<Kpi['key'], string> = { volume: '#0E1726', countries: '#2B3A8C', pathogens: '#2B3A8C', alarms: '#E5484D' }

function change(k: Kpi): string {
  if (k.change === null) return '—'
  if (k.change_kind === 'pct') return formatPct(k.change)
  return k.change > 0 ? `+${k.change}` : k.change < 0 ? `−${Math.abs(k.change)}` : '持平'
}
const value = (k: Kpi) => (k.key === 'volume' ? formatVolume(k.value) : String(k.value))
</script>

<template>
  <div class="kpi-row">
    <template v-if="error && !data">
      <div class="kpi-card err">加载失败：{{ error }}</div>
    </template>
    <template v-else-if="data">
      <div v-if="error" class="kpi-card err">更新失败，保留上次结果：{{ error }}</div>
      <div v-for="k in data" :key="k.key" class="kpi-card" :class="{ dim: loading }">
        <div class="kl"><span>{{ k.label }}</span><SourceBadge :source="k.source" /></div>
        <template v-if="k.key === 'alarms'">
          <div v-for="period in k.warning_periods" :key="`${period.start}-${period.end}`" class="kd num">预警时间：{{ period.start }} 至 {{ period.end }}</div>
        </template>
        <div class="kv num">{{ value(k) }}<small>{{ k.key === 'volume' && k.value >= 1e4 ? '' : k.unit }}</small></div>
        <div class="kd num">
          <template v-if="k.key === 'alarms' && k.note"><router-link class="alarm" :to="{ path: '/warning', query: $route.query }">● {{ k.note }}</router-link></template>
          <template v-else-if="k.key === 'alarms'">{{ k.forecast_origin ? '当前缓存最新批次无预警记录' : '暂无预测批次' }}</template>
          <template v-else>较上期 {{ change(k) }}</template>
        </div>
        <Sparkline class="sp" :values="k.spark" :color="SPARK[k.key]" />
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
.alarm { color: var(--alert); }
.sp { position: absolute; right: 14px; bottom: 14px; }
</style>
