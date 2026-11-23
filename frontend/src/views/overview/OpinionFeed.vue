<script setup lang="ts">
import { onBeforeUnmount, onMounted } from 'vue'
import { getOpinions } from '@/api/endpoints'
import ChartCard from '@/components/common/ChartCard.vue'
import { useAsync } from '@/composables/useAsync'
import { useFiltersStore } from '@/stores/filters'
import { useMetaStore } from '@/stores/meta'
import { daysBetween } from '@/utils/date'

const filters = useFiltersStore()
const meta = useMetaStore()
const { data, meta: m, loading, error, reload } = useAsync(() => getOpinions({ ...filters.params(), size: 20 }), () => filters.params())

let timer: number | undefined
onMounted(() => { timer = window.setInterval(reload, 60_000) })
onBeforeUnmount(() => window.clearInterval(timer))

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
    :empty="!data?.items.length" @retry="reload">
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
