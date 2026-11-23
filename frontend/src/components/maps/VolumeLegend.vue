<script setup lang="ts">
import { computed } from 'vue'
import { volumeLegend } from '@/utils/colors'

const props = defineProps<{ breaks: number[] }>()
const items = computed(() => volumeLegend(props.breaks))
</script>

<template>
  <div class="vlegend" aria-label="声量分级图例">
    <span class="t">所选时段声量（条）</span>
    <span v-for="it in items" :key="it.label" class="it"><i :style="{ background: it.color }"></i>{{ it.label }}</span>
    <span class="it surge"><b></b>声量突增</span>
  </div>
</template>

<style scoped>
.vlegend { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 10px; font-size: 11px; color: var(--ink-2); background: rgba(255, 255, 255, .9); padding: 3px 6px; border-radius: 4px; }
.t { color: var(--ink-3); }
.it { display: inline-flex; align-items: center; gap: 4px; }
.it i { width: 10px; height: 10px; border-radius: 50%; }
.surge b { width: 10px; height: 10px; border-radius: 50%; border: 1.5px solid var(--ink); box-shadow: 0 0 0 2px #fff inset; }
</style>
