import { defineStore } from 'pinia'
import { ref, watch } from 'vue'

const KEY = 'yq.demoMode'

export const useAppStore = defineStore('app', () => {
  const demoMode = ref(localStorage.getItem(KEY) === '1')
  watch(demoMode, (v) => localStorage.setItem(KEY, v ? '1' : '0'))
  function toggleDemo() { demoMode.value = !demoMode.value }
  return { demoMode, toggleDemo }
})
