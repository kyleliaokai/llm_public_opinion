<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { getOpinions } from '@/api/endpoints'
import ChartCard from '@/components/common/ChartCard.vue'
import { useAsync } from '@/composables/useAsync'
import { useFiltersStore } from '@/stores/filters'
import { useMetaStore } from '@/stores/meta'
import { daysBetween } from '@/utils/date'
import { loadCursorPage } from '@/utils/cursor'

const filters = useFiltersStore()
const meta = useMetaStore()
let requestId = 0
const cursor = ref<string | null>(null)
watch(() => filters.params(), () => { cursor.value = null; requestId += 1 }, { deep: true, flush: 'sync' })
async function loadOpinions(signal: AbortSignal) {
  const request = ++requestId
  const params = { ...filters.params(), size: 20 }
  return loadCursorPage((next) => getOpinions({ ...params, cursor: next }, signal), cursor.value,
    () => request === requestId && !signal.aborted, '新闻')
}
const { data, meta: m, loading, error, reload } = useAsync(loadOpinions, () => [filters.params(), cursor.value], undefined, { debounceMs: 150 })

function refresh() {
  if (cursor.value) cursor.value = null
  else void reload()
}

let timer: number | undefined
onMounted(() => {
  timer = window.setInterval(() => {
    if (!loading.value && (data.value?.items.length || !data.value?.next_cursor)) refresh()
  }, 60_000)
})
onBeforeUnmount(() => { requestId += 1; window.clearInterval(timer) })

function place(o: { province_name: string | null; country_name: string | null }) {
  return o.province_name ?? o.country_name ?? '未知地区'
}
function ago(pubTime: string): string {
  const asOf = meta.asOf
  if (!asOf) return pubTime.slice(0, 16)
  const d = daysBetween(pubTime.slice(0, 10), asOf)
  if (d <= 0) return `当日 ${pubTime.slice(11, 16)}`
  if (d < 30) return `${d} 天前`
  return pubTime.slice(0, 10)
}
const tag = (code: string) => meta.pathogenByCode(code)?.name_zh ?? code
</script>

<template>
  <ChartCard title="实时舆情" subtitle="判真样本" :source="m?.source" :note="m?.note" :loading="loading" :error="error"
    :has-data="!!data?.items.length" :empty="!data?.items.length"
    :empty-text="data?.next_cursor ? '当前批次未找到匹配新闻，可继续查找' : '当前筛选范围内暂无数据'" @retry="reload">
    <template #actions>
      <button v-if="data?.next_cursor && !data.items.length" :disabled="loading" @click="cursor = data.next_cursor">继续查找</button>
    </template>
    <ul class="feed">
      <li v-for="o in data?.items" :key="o.id" class="opinion-item">
        <div class="fm">
          <span class="src">{{ o.source ?? '未知来源' }}</span>
          <span>{{ place(o) }}</span>
          <span class="tags"><span v-for="p in o.pathogens.slice(0, 2)" :key="p" class="tg">{{ tag(p) }}</span></span>
        </div>
        <a v-if="o.url" class="ft" :href="o.url" target="_blank" rel="noopener noreferrer">{{ o.headline || o.summary }}</a>
        <div v-else class="ft">{{ o.headline || o.summary }}</div>
        <div class="tm num">{{ ago(o.pub_time) }}</div>
      </li>
    </ul>
  </ChartCard>
</template>

<style scoped>
.feed { list-style: none; margin: 0; padding: 0; position: absolute; inset: 10px 14px 14px; overflow-y: auto; }
.opinion-item { padding: 8px 0; border-top: 1px solid var(--line-soft); }
.opinion-item:first-child { border-top: none; padding-top: 0; }
.fm { display: flex; align-items: center; gap: 6px; font-size: 11px; color: var(--ink-3); }
.src { font-weight: 600; color: var(--ink-2); }
.tags { margin-left: auto; display: flex; gap: 4px; }
.tg { background: var(--track); color: var(--ink-2); padding: 0 6px; border-radius: 3px; }
.ft { display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; font-size: 12.5px; margin-top: 3px; color: var(--ink); }
a.ft:hover { text-decoration: underline; }
.tm { font-size: 11px; color: var(--ink-3); margin-top: 2px; }
</style>
