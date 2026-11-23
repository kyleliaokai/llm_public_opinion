<script setup lang="ts">
import { computed } from 'vue'
import { getKpis } from '@/api/endpoints'
import type { Kpi } from '@/api/types'
import Sparkline from '@/components/charts/Sparkline.vue'
import SourceBadge from '@/components/common/SourceBadge.vue'
import { useAsync } from '@/composables/useAsync'
import { useVolumeStatus } from '@/composables/useVolumeStatus'
import { useFiltersStore } from '@/stores/filters'
import { formatPct, formatVolume } from '@/utils/format'

const filters = useFiltersStore()
const { data: raw, loading, error, reload } = useAsync(() => getKpis(filters.params()), () => filters.params())
const vol = useVolumeStatus()

// 预警指标按声量口径计算：当前处于“预警”等级的病原数，与预警预测页同源
const data = computed<Kpi[] | null>(() => {
  if (!raw.value) return null
  const sel = vol.selected.value
  const alerting = sel.filter((r) => r.status.level === '预警')
  const n = vol.weeks.value.length
  const spark = Array.from({ length: Math.min(30, n) }, (_, k) => {
    const i = n - Math.min(30, n) + k
    return sel.filter((r) => r.status.history[i] === '预警').length
  })
  const prev = sel.filter((r) => r.status.history[n - 2] === '预警').length
  return raw.value.map((k) => k.key !== 'alarms' ? k : {
    ...k, label: '预警病原', unit: '种', value: alerting.length, source: 'mock' as const, spark,
    change: n >= 2 ? alerting.length - prev : null, change_kind: 'abs' as const,
    note: alerting.length ? alerting.slice(0, 3).map((r) => r.name).join('、') : null,
  })
})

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
    <template v-if="error">
      <div class="kpi-card err">加载失败：{{ error }} <button @click="reload">重试</button></div>
    </template>
    <template v-else-if="data">
      <div v-for="k in data" :key="k.key" class="kpi-card" :class="{ dim: loading }">
        <div class="kl"><span>{{ k.label }}</span><SourceBadge :source="k.source" /></div>
        <div class="kv num">{{ value(k) }}<small>{{ k.key === 'volume' && k.value >= 1e4 ? '' : k.unit }}</small></div>
        <div class="kd num">
          <template v-if="k.key === 'alarms' && k.note"><router-link class="alarm" :to="{ path: '/warning', query: $route.query }">● {{ k.note }}</router-link></template>
          <template v-else-if="k.key === 'alarms'">当前无病原处于预警</template>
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
