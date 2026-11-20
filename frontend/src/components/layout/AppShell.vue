<script setup lang="ts">
import { onMounted, ref } from 'vue'
import TopNav from './TopNav.vue'
import { apiGet } from '@/api/client'

const asOf = ref<string | null>(null)
onMounted(async () => {
  try {
    asOf.value = (await apiGet<{ as_of: string }>('/api/meta/as-of')).data.as_of
  } catch { /* banner handled in later tasks */ }
})
</script>

<template>
  <div class="shell">
    <TopNav :as-of="asOf" />
    <main class="content"><router-view /></main>
  </div>
</template>

<style scoped>
.shell { min-height: 100%; display: flex; flex-direction: column; }
.content { flex: 1; }
</style>
