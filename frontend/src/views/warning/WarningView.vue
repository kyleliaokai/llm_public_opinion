<script setup lang="ts">
import { ref } from 'vue'
// import { defineAsyncComponent } from 'vue'
import VolumeWarningView from './VolumeWarningView.vue'

// const ClinicalWarningView = defineAsyncComponent(() => import('./ClinicalWarningView.vue'))
const tab = ref('volume')
</script>

<template>
  <div class="warning-tabs" role="tablist" aria-label="预测数据类型">
    <button id="volume-tab" role="tab" :aria-selected="tab === 'volume'" aria-controls="volume-panel" @click="tab = 'volume'">声量监测与预测</button>
    <!-- <button id="clinical-tab" role="tab" :aria-selected="tab === 'clinical'" aria-controls="clinical-panel" @click="tab = 'clinical'">阳性率历史参考</button> -->
  </div>
  <div v-if="tab === 'volume'" id="volume-panel" role="tabpanel" aria-labelledby="volume-tab"><VolumeWarningView /></div>
  <!-- <div v-else id="clinical-panel" role="tabpanel" aria-labelledby="clinical-tab"><ClinicalWarningView /></div> -->
</template>

<style scoped>
.warning-tabs { display: flex; gap: 24px; padding: 0 20px; border-bottom: 1px solid var(--line); }
.warning-tabs button { position: relative; padding: 12px 0; border: 0; background: transparent; color: var(--ink-3); cursor: pointer; font-size: 12px; }
.warning-tabs button[aria-selected="true"] { color: var(--ink); font-weight: 500; }
.warning-tabs button[aria-selected="true"]::after { content: ''; position: absolute; bottom: -1px; left: 0; right: 0; height: 2px; background: var(--ink); }
.warning-tabs button:focus-visible { outline: 2px solid var(--primary); outline-offset: -2px; }
</style>
