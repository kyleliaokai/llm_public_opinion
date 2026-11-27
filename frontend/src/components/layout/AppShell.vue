<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import FilterBar from './FilterBar.vue'
import TopNav from './TopNav.vue'
import { useFiltersStore } from '@/stores/filters'
import { useMetaStore } from '@/stores/meta'

const route = useRoute()
const router = useRouter()
const filters = useFiltersStore()
const meta = useMetaStore()
const initError = ref<string | null>(null)
const notice = ref<string | null>(null)
const showFilters = computed(() => route.meta.filters === true)
const bare = computed(() => route.meta.bare === true)

const same = (a: Record<string, unknown>, b: Record<string, unknown>) => JSON.stringify(a) === JSON.stringify(b)
const routeQuery = () => Object.fromEntries(Object.entries(route.query).filter(([, v]) => typeof v === 'string')) as Record<string, string>

onMounted(async () => {
  try {
    await router.isReady()
    const asOf = await meta.loadAsOf()
    filters.coverageStart = meta.info?.coverage_start ?? asOf
    filters.applyQuery(route.query, asOf)
    filters.ready = false
    await meta.loadOptions({ start: filters.start, end: filters.end })
    if (!meta.error) {
      const removed = filters.sanitize(meta.known())
      if (removed.length) notice.value = `链接中的部分筛选项已不存在，已忽略：${removed.join('、')}`
    }
    filters.ready = true
  } catch (e) {
    initError.value = e instanceof Error ? e.message : String(e)
  }
})

// state -> URL
watch(() => filters.toQuery(), (q) => {
  if (filters.ready && !same(q, routeQuery())) router.replace({ query: q })
}, { deep: true })

// URL -> state (back/forward, pasted links within the SPA)
watch(() => route.query, () => {
  if (filters.ready && meta.asOf && !same(filters.toQuery(), routeQuery())) {
    filters.applyQuery(route.query, meta.asOf)
    filters.sanitize(meta.known())
  }
})

// option volumes follow the time range
watch(() => [filters.start, filters.end], ([start, end]) => {
  if (filters.ready) void meta.loadOptions({ start, end })
})
</script>

<template>
  <div v-if="bare" class="bare">
    <router-view v-if="filters.ready || route.path === '/login'" />
  </div>
  <div v-else class="shell">
    <TopNav />
    <div v-if="meta.info?.last_sync_status === 'failed'" class="banner">
      数据同步失败，当前显示 {{ meta.info.last_sync_at ?? '上一次成功同步' }} 时的数据
    </div>
    <div v-if="notice" class="banner notice">{{ notice }}<button aria-label="关闭" @click="notice = null">×</button></div>
    <div v-if="meta.error" class="banner">筛选项加载失败：{{ meta.error }}</div>
    <FilterBar v-if="showFilters && filters.ready" />
    <main class="content">
      <div v-if="initError" class="init-error">无法连接后端服务：{{ initError }}</div>
      <router-view v-else-if="filters.ready" />
    </main>
  </div>
</template>

<style scoped>
.shell { min-height: 100%; display: flex; flex-direction: column; }
.content { flex: 1; }
.banner { padding: 8px 20px; background: var(--mock-bg); color: var(--mock-fg); font-size: 12px; border-bottom: 1px solid var(--line); }
.notice { display: flex; align-items: center; justify-content: space-between; }
.notice button { border: none; background: none; color: inherit; font-size: 16px; cursor: pointer; line-height: 1; }
.init-error { padding: 80px 20px; text-align: center; color: var(--alert); }
</style>
