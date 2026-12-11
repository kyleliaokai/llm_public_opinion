<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { getOpinions } from '@/api/endpoints'
import ChartCard from '@/components/common/ChartCard.vue'
import { useAsync } from '@/composables/useAsync'
import { usePublications } from '@/composables/usePublications'
import { useSequentialCarousel } from '@/composables/useSequentialCarousel'
import { useFiltersStore } from '@/stores/filters'
import { useMetaStore } from '@/stores/meta'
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
const { data, meta: m, loading, error, reload } = useAsync(loadOpinions, () => [filters.params(), cursor.value])
usePublications({ datasets: ['domestic', 'overseas'] }, () => {
  // Cursors belong to a specific immutable news snapshot. Restart at the latest page on publication.
  if (cursor.value !== null) cursor.value = null
  else void reload()
})
const opinions = computed(() => data.value?.items ?? [])
const { index, moving, hovered, focused, visibleCount, trackItems, move } = useSequentialCarousel(opinions,
  { enabled: () => !loading.value && !error.value })

onBeforeUnmount(() => { requestId += 1 })

function place(o: { province_name: string | null; country_name: string | null }) {
  return o.province_name ?? o.country_name ?? '未知地区'
}
const publicationTime = (pubTime: string) => pubTime.replace('T', ' ').slice(0, 16)
const tag = (code: string) => meta.pathogenByCode(code)?.name_zh ?? code
</script>

<template>
  <ChartCard title="实时舆情" subtitle="判真样本" :source="m?.source" :note="m?.note" :loading="loading" :error="error"
    :has-data="!!data?.items.length" :empty="!data?.items.length"
    :empty-text="data?.next_cursor ? '当前批次未找到匹配新闻，可继续查找' : '当前筛选范围内暂无数据'" @retry="reload">
    <template #actions>
      <button v-if="data?.next_cursor && !data.items.length" :disabled="loading" @click="cursor = data.next_cursor">继续查找</button>
    </template>
    <div v-if="data?.items.length" class="feed-carousel" role="region" aria-label="实时舆情轮播" aria-roledescription="轮播"
      @mouseenter="hovered = true" @mouseleave="hovered = false" @focusin="focused = true" @focusout="focused = false">
    <div class="feed-viewport">
    <ul class="feed" :class="{ 'is-moving': moving }" :style="{ '--visible-count': visibleCount }" :aria-label="`第${index + 1}条，共${opinions.length}条`">
      <li v-for="{ item: o, slot, buffer } in trackItems" :key="slot" class="opinion-item" :aria-hidden="buffer || undefined">
        <div class="fm">
          <span class="src">{{ o.source ?? '未知来源' }}</span>
          <span>{{ place(o) }}</span>
          <span class="tags"><span v-for="p in o.pathogens.slice(0, 2)" :key="p" class="tg">{{ tag(p) }}</span></span>
          <time class="tm num" :datetime="o.pub_time">{{ publicationTime(o.pub_time) }}</time>
        </div>
        <a v-if="o.url" class="ft" :href="o.url" :tabindex="buffer ? -1 : undefined" target="_blank" rel="noopener noreferrer">{{ o.headline || o.summary }}</a>
        <div v-else class="ft">{{ o.headline || o.summary }}</div>
      </li>
    </ul>
    </div>
    <footer v-if="opinions.length > 1" class="feed-controls">
      <button type="button" aria-label="上一条舆情" @click="move(-1)">上一条</button>
      <span class="num">{{ index + 1 }} <i>/ {{ opinions.length }}</i></span>
      <button type="button" aria-label="下一条舆情" @click="move(1)">下一条</button>
    </footer>
    </div>
  </ChartCard>
</template>

<style scoped>
.feed-carousel { display: flex; flex-direction: column; position: absolute; inset: 10px 14px 14px; min-height: 0; gap: 6px; }
.feed-viewport { flex: 1; min-height: 0; overflow: hidden; }
.feed { list-style: none; margin: 0; padding: 0; height: 100%; display: flex; flex-direction: column; }
.feed.is-moving { transform: translateY(calc(-100% / var(--visible-count))); transition: transform .45s ease-in-out; }
.opinion-item { flex: 0 0 calc(100% / var(--visible-count)); box-sizing: border-box; padding: 3px 0; border-top: 1px solid var(--line-soft); min-height: 0; overflow: hidden; }
.opinion-item:first-child { border-top: none; }
.fm { display: flex; align-items: center; gap: 6px; font-size: 11px; line-height: 1.2; color: var(--ink-3); }
.src { font-weight: 600; color: var(--ink-2); }
.tags { margin-left: auto; display: flex; gap: 4px; }
.tg { background: var(--track); color: var(--ink-2); padding: 0 6px; border-radius: 3px; }
.ft { display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; font-size: 12.5px; line-height: 1.35; margin-top: 2px; color: var(--ink); }
a.ft:hover { text-decoration: underline; }
.tm { font-size: 10px; line-height: 1.2; color: var(--ink-3); white-space: nowrap; }
.feed-controls { display: flex; justify-content: space-between; align-items: center; border-top: 1px solid var(--line-soft); padding-top: 5px; font-size: 10px; color: var(--ink-3); }
.feed-controls button { background: none; border: 0; padding: 0; font: inherit; color: var(--ink-2); cursor: pointer; }
.feed-controls button:focus-visible { outline: 2px solid var(--primary); outline-offset: 2px; }
.feed-controls i { font-style: normal; }
@media (prefers-reduced-motion: reduce) { .feed.is-moving { transition: none; } }
</style>
