<script setup lang="ts">
// 智能体回答与报告正文的渲染器。块类型对应 Dify 输出约定：标题、段落、列表、风险摘要、```chart 图表块、表格。
import type { EChartsOption } from 'echarts'
import EChart from '@/components/charts/EChart.vue'
import { SERIES_COLORS } from '@/theme/chart'

export type Block =
  | { type: 'h'; text: string; id?: string }
  | { type: 'p'; text: string; muted?: boolean }
  | { type: 'list'; items: string[]; ordered?: boolean }
  | { type: 'risk'; level: '常态' | '关注' | '预警' | '高'; title: string; metrics: { label: string; value: string }[] }
  | { type: 'chart'; chart: { type: 'line' | 'bar'; title: string; x: string[]; series: { name: string; data: number[] }[]; unit?: string; threshold?: number } }
  | { type: 'table'; columns: string[]; rows: (string | number)[][] }

defineProps<{ blocks: Block[]; compact?: boolean }>()

const LEVEL: Record<string, string> = { 常态: '#8A93A3', 关注: '#fab219', 预警: '#E5484D', 高: '#E5484D' }

function option(c: Extract<Block, { type: 'chart' }>['chart']): EChartsOption {
  return {
    grid: { left: 8, right: 24, top: c.series.length > 1 ? 30 : 14, bottom: 4, containLabel: true },
    legend: c.series.length > 1 ? { top: 0, left: 0 } : undefined,
    tooltip: { trigger: 'axis', valueFormatter: (v: any) => `${v}${c.unit ?? ''}` },
    xAxis: { type: 'category', data: c.x, boundaryGap: c.type === 'bar' },
    yAxis: { type: 'value', max: c.threshold != null ? (v: { max: number }) => Math.ceil(Math.max(v.max, c.threshold! * 1.08)) : undefined },
    series: c.series.map((s, i) => ({
      name: s.name, type: c.type, data: s.data, symbol: 'none', smooth: 0.2, barMaxWidth: 18,
      lineStyle: { width: 2, color: i === 0 ? '#2B3A8C' : SERIES_COLORS[i] }, itemStyle: { color: i === 0 ? '#2B3A8C' : SERIES_COLORS[i], borderRadius: c.type === 'bar' ? [3, 3, 0, 0] : 0 },
      areaStyle: c.type === 'line' && c.series.length === 1 ? { color: '#2B3A8C', opacity: 0.08 } : undefined,
      markLine: c.threshold != null && i === 0 ? { silent: true, symbol: 'none', lineStyle: { color: '#E5484D', type: 'dashed' }, label: { formatter: '阈值', color: '#E5484D' }, data: [{ yAxis: c.threshold }] } : undefined,
    })),
  }
}

/** 把 [1] [2] 这样的引用标记渲染成上标。 */
function cite(text: string) {
  return text.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/\[(\d+)\]/g, '<sup class="cite">$1</sup>').replace(/\*\*(.+?)\*\*/g, '<b>$1</b>')
}
</script>

<template>
  <div class="rich" :class="{ compact }">
    <template v-for="(b, i) in blocks" :key="i">
      <h3 v-if="b.type === 'h'" :id="b.id">{{ b.text }}</h3>
      <p v-else-if="b.type === 'p'" :class="{ muted: b.muted }" v-html="cite(b.text)"></p>
      <component :is="b.ordered ? 'ol' : 'ul'" v-else-if="b.type === 'list'">
        <li v-for="(it, k) in b.items" :key="k" v-html="cite(it)"></li>
      </component>
      <div v-else-if="b.type === 'risk'" class="risk" :style="{ '--lv': LEVEL[b.level] }">
        <div class="risk-lv"><i></i>{{ b.level === '高' ? '高风险' : b.level }}</div>
        <div class="risk-t">{{ b.title }}</div>
        <dl><div v-for="m in b.metrics" :key="m.label"><dt>{{ m.label }}</dt><dd class="num">{{ m.value }}</dd></div></dl>
      </div>
      <figure v-else-if="b.type === 'chart'" class="chart">
        <figcaption>{{ b.chart.title }}</figcaption>
        <EChart :option="option(b.chart)" :height="compact ? '180px' : '220px'" />
      </figure>
      <table v-else-if="b.type === 'table'" class="tbl">
        <thead><tr><th v-for="c in b.columns" :key="c">{{ c }}</th></tr></thead>
        <tbody><tr v-for="(r, k) in b.rows" :key="k"><td v-for="(v, j) in r" :key="j" :class="{ num: typeof v === 'number' }">{{ v }}</td></tr></tbody>
      </table>
    </template>
  </div>
</template>

<style scoped>
.rich { font-size: 14px; line-height: 1.75; color: var(--ink); }
.rich.compact { font-size: 13.5px; }
.rich h3 { font-size: 15px; font-weight: 600; margin: 18px 0 6px; }
.rich h3:first-child { margin-top: 0; }
.rich p { margin: 6px 0; }
.rich p.muted { color: var(--ink-3); font-size: 12px; }
.rich ul, .rich ol { margin: 6px 0; padding-left: 20px; }
.rich li { margin: 3px 0; }
.rich :deep(.cite) { font-size: 10px; color: var(--primary); background: #EEF0F8; border-radius: 3px; padding: 0 4px; margin-left: 2px; cursor: default; }
.risk { border: 1px solid var(--line); border-radius: 8px; padding: 12px 14px; margin: 10px 0; display: grid; grid-template-columns: auto 1fr; gap: 4px 16px; align-items: center; }
.risk-lv { display: flex; align-items: center; gap: 6px; font-size: 18px; font-weight: 600; color: var(--lv); grid-row: span 2; }
.risk-lv i { width: 10px; height: 10px; border-radius: 50%; background: var(--lv); }
.risk-t { font-size: 13px; color: var(--ink-2); }
.risk dl { display: flex; gap: 22px; margin: 0; }
.risk dt { font-size: 11px; color: var(--ink-3); }
.risk dd { margin: 0; font-size: 15px; }
.chart { margin: 10px 0; border: 1px solid var(--line-soft); border-radius: 8px; padding: 10px 12px; }
.chart figcaption { font-size: 12px; font-weight: 600; margin-bottom: 4px; }
.tbl { width: 100%; border-collapse: collapse; font-size: 12.5px; margin: 8px 0; }
.tbl th { text-align: left; font-weight: 500; color: var(--ink-2); border-bottom: 1px solid var(--line); padding: 6px 8px; }
.tbl td { border-bottom: 1px solid var(--line-soft); padding: 6px 8px; }
.tbl td.num { text-align: right; }
</style>
