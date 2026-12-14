<script setup lang="ts">
import * as echarts from 'echarts'
import type { EChartsOption } from 'echarts'
import { onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import { baseChartTheme } from '@/theme/chart'

const props = withDefaults(defineProps<{ option: EChartsOption; height?: string }>(), { height: '260px' })
const emit = defineEmits<{ click: [params: unknown]; datazoom: [params: unknown] }>()
const el = ref<HTMLDivElement>()
const chart = shallowRef<echarts.ECharts>()
let ro: ResizeObserver | undefined

echarts.registerTheme('yq', baseChartTheme)

onMounted(() => {
  chart.value = echarts.init(el.value!, 'yq', { renderer: 'canvas' })
  chart.value.setOption(props.option)
  chart.value.on('click', (p) => emit('click', p))
  chart.value.on('datazoom', (p) => emit('datazoom', p))
  ro = new ResizeObserver(() => chart.value?.resize())
  ro.observe(el.value!)
})
watch(() => props.option, (o) => chart.value?.setOption(o, { notMerge: true }), { deep: true })
onBeforeUnmount(() => {
  ro?.disconnect()
  chart.value?.dispose()
})
defineExpose({ chart })
</script>

<template>
  <div ref="el" class="echart" :style="{ height }"></div>
</template>

<style scoped>
.echart { width: 100%; }
</style>
