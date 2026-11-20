<script setup lang="ts">
import { useRoute } from 'vue-router'
const route = useRoute()
</script>

<template>
  <div class="placeholder">
    <h2>{{ route.meta.title }}</h2>
    <p>该页面将在 {{ route.meta.milestone ?? 'M2–M5' }} 交付</p>
  </div>
</template>

<style scoped>
.placeholder { padding: 120px 20px; text-align: center; color: var(--ink-2); }
.placeholder h2 { color: var(--ink); font-weight: 600; margin: 0 0 8px; font-size: 20px; }
</style>
