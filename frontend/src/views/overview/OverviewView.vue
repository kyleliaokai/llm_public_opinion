<script setup lang="ts">
import { computed } from 'vue'
import { getChina, getWorld } from '@/api/endpoints'
import ChartCard from '@/components/common/ChartCard.vue'
import ChinaMap from '@/components/maps/ChinaMap.vue'
import WorldDotMap from '@/components/maps/WorldDotMap.vue'
import { useAsync } from '@/composables/useAsync'
import { useFiltersStore } from '@/stores/filters'
import CountryRanking from './CountryRanking.vue'
import KpiRow from './KpiRow.vue'
import OpinionFeed from './OpinionFeed.vue'
import PathogenDonut from './PathogenDonut.vue'
import SurgeList from './SurgeList.vue'
import VolumeTrend from './VolumeTrend.vue'
import { provideOverviewTrend } from './useOverviewTrend'

const filters = useFiltersStore()
provideOverviewTrend()
const isChina = computed(() => filters.country === 'CHN')

// The map and the ranking ignore the selected region: they always show the full layer (world or China).
const mapParams = () => ({ start: filters.start, end: filters.end, pathogens: filters.pathogens.join(',') || undefined })
const world = useAsync((signal) => getWorld(mapParams(), signal), () => JSON.stringify(mapParams()),
  { datasets: ['daily_count'], enabled: () => !isChina.value },
  { enabled: () => !isChina.value, debounceMs: 150 })
const china = useAsync((signal) => getChina(mapParams(), signal), () => JSON.stringify(mapParams()),
  { datasets: ['daily_count'], enabled: () => isChina.value },
  { enabled: () => isChina.value, debounceMs: 150 })

const layer = computed(() => (isChina.value ? china : world))
const rows = computed(() => isChina.value
  ? (china.data.value?.items ?? []).map((i) => ({ id: i.code, name: i.name, value: i.value, surge: i.surge }))
  : (world.data.value?.items ?? []).map((i) => ({ id: i.iso3, name: i.name, value: i.value, surge: i.surge })))
const selectedId = computed(() => (isChina.value ? filters.province : filters.country))

function onSelect(id: string) {
  if (isChina.value) filters.setProvince(filters.province === id ? null : id)
  else filters.setCountry(filters.country === id ? null : id)
}
</script>

<template>
  <div class="overview">
    <KpiRow />
    <div class="row main">
      <CountryRanking :rows="rows" :mode="isChina ? 'china' : 'world'" :selected="selectedId" :source="layer.meta.value?.source"
        :loading="layer.loading.value" :error="layer.error.value" @select="onSelect" @retry="layer.reload()" />
      <ChartCard :title="isChina ? '中国舆情态势' : '全球舆情态势'" subtitle="按声量分级着色" :source="layer.meta.value?.source"
        :note="layer.meta.value?.note" :loading="layer.loading.value" :has-data="!!layer.data.value" :error="layer.error.value" @retry="layer.reload()">
        <ChinaMap v-if="isChina" :items="china.data.value?.items ?? []" :max="china.data.value?.max ?? 0"
          :selected="filters.province" @select="(c) => filters.setProvince(c)" @back="filters.setCountry(null)" />
        <WorldDotMap v-else :items="world.data.value?.items ?? []" :max="world.data.value?.max ?? 0"
          :selected="filters.country" @select="onSelect" />
      </ChartCard>
      <div class="side">
        <div class="side-inner">
          <PathogenDonut />
          <OpinionFeed />
        </div>
      </div>
    </div>
    <div class="row bottom">
      <VolumeTrend />
      <SurgeList />
    </div>
  </div>
</template>

<style scoped>
.overview { display: flex; flex-direction: column; gap: var(--gap); padding: 14px 20px 24px; min-width: 1280px; }
.row { display: grid; gap: var(--gap); }
.main { grid-template-columns: 260px minmax(0, 1fr) 320px; align-items: stretch; }
.main > :deep(.card) { height: 100%; }
/* the map card sets the row height; the side column fits into it and the feed scrolls */
.side { position: relative; min-height: 0; }
.side-inner { position: absolute; inset: 0; display: flex; flex-direction: column; gap: var(--gap); }
.side-inner > :deep(.card:last-child) { flex: 1; min-height: 0; overflow: hidden; }
.bottom { grid-template-columns: 2fr 1fr; }
</style>
