import { defineStore } from 'pinia'
import { ref, watch } from 'vue'
import type { SnapshotInfo } from '@/api/types'

const KEY = 'yq.demoMode'

export const useAppStore = defineStore('app', () => {
  const demoMode = ref(localStorage.getItem(KEY) === '1')
  const snapshot = ref<SnapshotInfo | null>(null)
  watch(demoMode, (v) => localStorage.setItem(KEY, v ? '1' : '0'))
  function toggleDemo() { demoMode.value = !demoMode.value }
  return { demoMode, toggleDemo, snapshot }
})
