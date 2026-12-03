<script setup lang="ts">
import * as echarts from 'echarts'
import type { EChartsOption } from 'echarts'
import { computed, onMounted, ref, shallowRef } from 'vue'
import EChart from '@/components/charts/EChart.vue'
import { INK, NO_DATA, STATUS } from '@/theme/chart'
import { classColor, volumeBreaks } from '@/utils/colors'
import { formatVolume } from '@/utils/format'
import { loadChinaGeo } from './project'
import VolumeLegend from './VolumeLegend.vue'

export interface ProvinceItem { code: string; name: string; value: number; surge: boolean }

const props = withDefaults(defineProps<{ items: ProvinceItem[]; max: number; selected: string | null; height?: string }>(), { height: '420px' })
const emit = defineEmits<{ select: [code: string]; back: [] }>()

const NINE_DASH = '100000_JD'
const centroids = shallowRef<Record<string, [number, number]>>({})
const ready = ref(false)
const failed = ref(false)

onMounted(async () => {
  try {
    const geo = await loadChinaGeo()
    for (const f of geo.features) f.properties.adcode = String(f.properties.adcode)
    if (!echarts.getMap('china-yq')) echarts.registerMap('china-yq', geo)
    centroids.value = Object.fromEntries(geo.features
      .filter((f: any) => /^\d{6}$/.test(f.properties.adcode))
      .map((f: any) => [f.properties.adcode, f.properties.centroid ?? f.properties.center]))
    ready.value = true
  } catch { failed.value = true }
})

const breaks = computed(() => volumeBreaks(props.items.map((i) => i.value)))
const option = computed((): EChartsOption => {
  const b = breaks.value
  const n = b.length + 1
  const pieces = Array.from({ length: n }, (_, i) => ({
    ...(i > 0 ? { gte: b[i - 1] } : {}), ...(i < n - 1 ? { lt: b[i] } : {}), color: classColor(i, n),
  }))
  const byCode = new Map(props.items.map((i) => [i.code, i]))
  const opt: EChartsOption = {
    tooltip: {
      trigger: 'item',
      formatter: (p: any) => {
        const it = byCode.get(p.name)
        if (!it) return ''
        return `<b>${it.name}</b>&nbsp;&nbsp;${formatVolume(it.value)} 条${it.surge ? `&nbsp;&nbsp;<span style="color:${STATUS.alert};font-weight:600">▲ 突增</span>` : ''}`
      },
    },
    visualMap: { type: 'piecewise', show: false, seriesIndex: 0, pieces },
    geo: {
      map: 'china-yq', nameProperty: 'adcode', roam: false, layoutCenter: ['50%', '47%'], layoutSize: '90%',
      itemStyle: { areaColor: NO_DATA, borderColor: '#FFFFFF', borderWidth: 0.8 },
      emphasis: { label: { show: false }, itemStyle: { areaColor: undefined, borderColor: INK, borderWidth: 1.2 } },
      select: { disabled: true },
      regions: [
        { name: NINE_DASH, itemStyle: { areaColor: '#8A93A3', borderColor: '#8A93A3' }, emphasis: { disabled: true }, tooltip: { show: false } },
        ...(props.selected ? [{ name: props.selected, itemStyle: { borderColor: INK, borderWidth: 1.6 } }] : []),
      ],
    },
    series: [
      {
        type: 'map', geoIndex: 0, map: 'china-yq',
        data: props.items.map((i) => ({ name: i.code, value: i.value })),
      },
      {
        type: 'effectScatter', coordinateSystem: 'geo', symbolSize: 7, rippleEffect: { scale: 3, brushType: 'stroke' },
        symbol: 'circle', itemStyle: { color: 'transparent', borderColor: INK, borderWidth: 1.5 }, tooltip: { show: false }, silent: true,
        data: props.items.filter((i) => i.surge && centroids.value[i.code]).map((i) => ({ name: i.code, value: centroids.value[i.code] })),
      } as any,
    ],
  }
  return opt
})

function onClick(p: any) {
  const code = p?.name
  if (typeof code === 'string' && /^\d{6}$/.test(code) && props.items.some((i) => i.code === code)) emit('select', code)
}
</script>

<template>
  <div class="china-map">
    <button class="back" @click="emit('back')">← 返回全球</button>
    <div v-if="failed" class="map-err">地图数据加载失败</div>
    <EChart v-else-if="ready" :option="option" :height="height" @click="onClick" />
    <VolumeLegend class="surge-legend" :breaks="breaks" />
  </div>
</template>

<style scoped>
.china-map { position: relative; }
.back { position: absolute; top: 0; left: 0; z-index: 2; border: 1px solid var(--line); background: var(--bg); border-radius: 6px; padding: 3px 10px; font-size: 12px; cursor: pointer; color: var(--ink); }
.back:hover { border-color: var(--ink); }
.surge-legend { position: absolute; left: 0; bottom: 0; }
.map-err { padding: 60px; text-align: center; color: var(--ink-3); }
</style>
