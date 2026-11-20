<script setup lang="ts">
import * as echarts from 'echarts'
import type { EChartsOption } from 'echarts'
import { computed, onMounted, ref, shallowRef } from 'vue'
import EChart from '@/components/charts/EChart.vue'
import { INK, NO_DATA, SEQ_RAMP, STATUS } from '@/theme/chart'
import { formatVolume } from '@/utils/format'
import { loadChinaGeo } from './project'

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

const option = computed((): EChartsOption => {
  const maxLog = Math.log1p(Math.max(props.max, 1))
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
    visualMap: {
      type: 'continuous', min: 0, max: maxLog, inRange: { color: SEQ_RAMP }, calculable: false, seriesIndex: 0,
      left: 0, bottom: 0, orient: 'horizontal', itemWidth: 8, itemHeight: 84, text: ['高', '低'], textStyle: { fontSize: 11 },
      formatter: () => '',
    },
    geo: {
      map: 'china-yq', nameProperty: 'adcode', roam: false, top: 8, bottom: 28, left: 8, right: 8,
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
        data: props.items.map((i) => ({ name: i.code, value: Math.log1p(i.value) })),
      },
      {
        type: 'effectScatter', coordinateSystem: 'geo', symbolSize: 7, rippleEffect: { scale: 3, brushType: 'stroke' },
        itemStyle: { color: STATUS.alert }, tooltip: { show: false }, silent: true,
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
    <span class="surge-legend"><b></b>声量突增</span>
  </div>
</template>

<style scoped>
.china-map { position: relative; }
.back { position: absolute; top: 0; left: 0; z-index: 2; border: 1px solid var(--line); background: var(--bg); border-radius: 6px; padding: 3px 10px; font-size: 12px; cursor: pointer; color: var(--ink); }
.back:hover { border-color: var(--ink); }
.surge-legend { position: absolute; left: 130px; bottom: 2px; display: inline-flex; align-items: center; gap: 4px; font-size: 11px; color: var(--ink-2); }
.surge-legend b { width: 8px; height: 8px; border-radius: 50%; background: var(--alert); }
.map-err { padding: 60px; text-align: center; color: var(--ink-3); }
</style>
