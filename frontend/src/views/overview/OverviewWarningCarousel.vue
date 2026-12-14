<script setup lang="ts">
import { computed } from 'vue'
import { getOverviewWarnings } from '@/api/endpoints'
import { useAsync } from '@/composables/useAsync'
import { useFiltersStore } from '@/stores/filters'
import { useMetaStore } from '@/stores/meta'
import FilteredWarningCarousel from '@/views/warning/FilteredWarningCarousel.vue'

const filters = useFiltersStore()
const meta = useMetaStore()
const pathogenCodes = computed(() => filters.pathogens.length ? filters.pathogens : meta.pathogens.map(p => p.code))
const params = computed(() => ({ ...filters.params(), pathogens: pathogenCodes.value.join(',') }))
const scopeKey = computed(() => JSON.stringify(params.value))
const enabled = () => filters.ready && pathogenCodes.value.length > 0
const req = useAsync(signal => getOverviewWarnings(params.value, signal), scopeKey,
  { datasets: ['daily_count'], enabled }, { enabled })
const items = computed(() => (req.data.value?.items ?? []).filter(item => item.category === 'pathogen'))
const countryLabel = computed(() => {
  const country = filters.country ? meta.countryByIso(filters.country)?.name_zh ?? filters.country : '全球'
  const province = filters.country === 'CHN' && filters.province
    ? meta.provinceByCode(filters.province)?.name_zh ?? filters.province : ''
  return province ? `${country} · ${province}` : country
})
const scopeLabel = computed(() => filters.pathogens.length
  ? filters.pathogens.map(code => meta.pathogenByCode(code)?.name_zh ?? code).join('、') : '全部病原')
</script>

<template>
  <FilteredWarningCarousel :items="items" :country="countryLabel" :scope-label="scopeLabel" hide-scope empty-text="暂无预警" error-text="暂无预警"
    :cutoff="req.data.value?.query_end" :scope-key="scopeKey"
    :loading="req.loading.value || !enabled()" :error="req.error.value" />
</template>
