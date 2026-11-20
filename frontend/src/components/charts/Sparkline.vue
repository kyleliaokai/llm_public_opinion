<script setup lang="ts">
import { computed } from 'vue'
const props = withDefaults(defineProps<{ values: number[]; color: string; width?: number; height?: number }>(), { width: 96, height: 30 })
const pts = computed(() => {
  const v = props.values
  if (v.length < 2) return null
  const max = Math.max(...v)
  const min = Math.min(...v)
  const span = max - min || 1
  return v.map((x, i) => [(i / (v.length - 1)) * props.width, props.height - 3 - ((x - min) / span) * (props.height - 6)])
})
const line = computed(() => pts.value?.map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join(' ') ?? '')
const area = computed(() => (pts.value ? `0,${props.height} ${line.value} ${props.width},${props.height}` : ''))
</script>

<template>
  <svg v-if="pts" :viewBox="`0 0 ${width} ${height}`" :width="width" :height="height" class="spark" aria-hidden="true">
    <polygon :points="area" :fill="color" fill-opacity="0.12" />
    <polyline :points="line" fill="none" :stroke="color" stroke-width="2" stroke-linejoin="round" stroke-linecap="round" />
  </svg>
</template>
