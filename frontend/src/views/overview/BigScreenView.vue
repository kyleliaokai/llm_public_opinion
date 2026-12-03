<script setup lang="ts">
// 大屏模式：固定 1920×1080 画布按窗口等比缩放，沿用 A 风格白底；病原自动轮播。
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { getWorld } from '@/api/endpoints'
import ChartCard from '@/components/common/ChartCard.vue'
import WorldDotMap from '@/components/maps/WorldDotMap.vue'
import { useAsync } from '@/composables/useAsync'
import { useFiltersStore } from '@/stores/filters'
import { useMetaStore } from '@/stores/meta'
import { volumeBreaks, volumeColor } from '@/utils/colors'
import { formatVolume } from '@/utils/format'
import KpiRow from './KpiRow.vue'
import OpinionFeed from './OpinionFeed.vue'
import PathogenDonut from './PathogenDonut.vue'
import SurgeList from './SurgeList.vue'
import VolumeTrend from './VolumeTrend.vue'
import { provideOverviewTrend } from './useOverviewTrend'

const router = useRouter()
const filters = useFiltersStore()
provideOverviewTrend()
const meta = useMetaStore()
const scale = ref(1)
const now = ref(new Date())
const rotating = ref(true)
let clock = 0
let rot = 0

const mapParams = () => ({ start: filters.start, end: filters.end, pathogens: filters.pathogens.join(',') || undefined })
const world = useAsync((signal) => getWorld(mapParams(), signal), () => JSON.stringify(mapParams()),
  { datasets: ['daily_count'] }, { debounceMs: 150 })
const top = computed(() => (world.data.value?.items ?? []).slice(0, 8))
const breaks = computed(() => volumeBreaks((world.data.value?.items ?? []).map((i) => i.value)))
const loop = computed(() => [[], ...meta.pathogens.filter((p) => p.color).slice(0, 5).map((p) => [p.code])])
const current = computed(() => (filters.pathogens.length ? filters.pathogens.map((c) => meta.pathogenByCode(c)?.name_zh).join('、') : '全部病原'))

function fit() { scale.value = Math.min(window.innerWidth / 1920, window.innerHeight / 1080) }
onMounted(() => {
  fit()
  window.addEventListener('resize', fit)
  clock = window.setInterval(() => (now.value = new Date()), 1000)
  let i = 0
  rot = window.setInterval(() => {
    if (!rotating.value || !loop.value.length) return
    i = (i + 1) % loop.value.length
    filters.pathogens = loop.value[i]
  }, 12000)
})
onBeforeUnmount(() => {
  window.removeEventListener('resize', fit)
  clearInterval(clock)
  clearInterval(rot)
})
const time = computed(() => now.value.toLocaleTimeString('zh-CN', { hour12: false }))
const date = computed(() => now.value.toLocaleDateString('zh-CN', { year: 'numeric', month: 'long', day: 'numeric', weekday: 'long' }))
</script>

<template>
  <div class="stage">
    <div class="canvas" :style="{ transform: `scale(${scale})` }">
      <header class="bs-h">
        <div class="logo"><span class="mark"></span><b>全球传染病舆情态势</b></div>
        <div class="now"><span class="cur">{{ current }}</span><span class="as-of num">数据截至 {{ meta.asOf }}</span></div>
        <div class="clock"><b class="num">{{ time }}</b><span>{{ date }}</span></div>
        <div class="ctl">
          <button :class="{ on: rotating }" @click="rotating = !rotating">{{ rotating ? '轮播中' : '已暂停' }}</button>
          <button @click="router.push({ path: '/overview', query: filters.toQuery() })">退出大屏</button>
        </div>
      </header>
      <KpiRow class="kpis" />
      <div class="mid">
        <ChartCard title="国家声量排行" subtitle="TOP8" :source="world.meta.value?.source" class="rank-card"
          :loading="world.loading.value" :has-data="!!world.data.value" :error="world.error.value" @retry="world.reload()">
          <ol class="rank">
            <li v-for="(r, i) in top" :key="r.iso3"><span class="n num">{{ i + 1 }}</span><b>{{ r.name }}<em v-if="r.surge">▲</em></b>
              <span class="bar"><i :style="{ width: (r.value / (top[0]?.value || 1)) * 100 + '%', background: volumeColor(r.value, breaks) }"></i></span><span class="v num">{{ formatVolume(r.value) }}</span></li>
          </ol>
        </ChartCard>
        <ChartCard title="全球舆情态势" :subtitle="current" :source="world.meta.value?.source" class="map-card"
          :loading="world.loading.value" :has-data="!!world.data.value" :error="world.error.value" @retry="world.reload()">
          <WorldDotMap :items="world.data.value?.items ?? []" :max="world.data.value?.max ?? 0" :selected="null" />
        </ChartCard>
        <div class="side"><PathogenDonut /><OpinionFeed class="feed-card" /></div>
      </div>
      <div class="bot"><VolumeTrend /><SurgeList /></div>
    </div>
  </div>
</template>

<style scoped>
.stage { position: fixed; inset: 0; background: #fff; overflow: hidden; }
.canvas { width: 1920px; height: 1080px; transform-origin: 0 0; padding: 20px 28px 24px; display: grid; grid-template-rows: auto auto 1fr auto; gap: 14px; }
.bs-h { display: grid; grid-template-columns: 1fr auto auto auto; gap: 40px; align-items: center; border-bottom: 1px solid var(--ink); padding-bottom: 12px; }
.logo { display: flex; align-items: center; gap: 12px; font-size: 26px; letter-spacing: 1px; }
.mark { width: 30px; height: 30px; border-radius: 8px; background: var(--ink); box-shadow: inset 0 0 0 7px var(--ink), inset 0 0 0 9px var(--alert); }
.now { display: flex; flex-direction: column; align-items: flex-end; }
.cur { font-size: 18px; font-weight: 600; }
.as-of { font-size: 13px; color: var(--ink-3); }
.clock { display: flex; flex-direction: column; align-items: flex-end; }
.clock b { font-size: 30px; font-weight: 300; letter-spacing: 1px; }
.clock span { font-size: 13px; color: var(--ink-3); }
.ctl { display: flex; gap: 8px; }
.ctl button { height: 32px; padding: 0 14px; border-radius: 6px; border: 1px solid var(--line); background: #fff; font-size: 13px; cursor: pointer; color: var(--ink-2); }
.ctl button.on { border-color: var(--ink); color: var(--ink); }
.kpis :deep(.kv) { font-size: 40px; }
.mid { display: grid; grid-template-columns: 340px 1fr 400px; gap: 14px; min-height: 0; }
.mid > :deep(.card) { height: 100%; }
.side { display: flex; flex-direction: column; gap: 14px; min-height: 0; }
.side .feed-card { flex: 1; min-height: 0; overflow: hidden; }
.map-card :deep(.card-b) { justify-content: center; }
.rank { list-style: none; margin: 0; padding: 0; }
.rank li { display: grid; grid-template-columns: 20px 84px 1fr 64px; gap: 10px; align-items: center; padding: 9px 0; font-size: 15px; border-bottom: 1px solid var(--line-soft); }
.rank .n { color: var(--ink-3); font-size: 13px; }
.rank b { font-weight: 500; }
.rank em { font-style: normal; color: var(--alert); font-size: 11px; margin-left: 4px; }
.rank .bar { height: 8px; background: var(--track); border-radius: 4px; overflow: hidden; }
.rank .bar i { display: block; height: 100%; }
.rank .v { text-align: right; }
.bot { display: grid; grid-template-columns: 2fr 1fr; gap: 14px; }
.bot :deep(.echart) { height: 210px !important; }
</style>
