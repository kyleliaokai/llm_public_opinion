<script setup lang="ts">
import { ref } from 'vue'
import { agentApi } from '@/api/agent'
import { errorText } from '@/agent/errors'
import { ApiError } from '@/api/client'

const emit = defineEmits<{ passed: [] }>()

const code = ref('')
const error = ref('')
const busy = ref(false)

async function submit() {
  if (!code.value || busy.value) return
  busy.value = true
  error.value = ''
  try {
    await agentApi.login(code.value)
    emit('passed')
  } catch (e) {
    if (e instanceof ApiError && e.status === 401) error.value = '访问码不正确'
    else error.value = errorText(e)
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <form class="gate" @submit.prevent="submit">
    <span class="mark"></span>
    <h2>请输入访问码</h2>
    <p>智能体工作台仅对受邀专家开放，访问码由平台管理员提供。</p>
    <input v-model="code" type="password" autocomplete="current-password" placeholder="访问码" autofocus />
    <small v-if="error" class="err">{{ error }}</small>
    <button type="submit" :disabled="!code || busy">{{ busy ? '正在验证…' : '进入工作台' }}</button>
  </form>
</template>

<style scoped>
.gate { width: 340px; display: flex; flex-direction: column; gap: 10px; }
.mark { width: 22px; height: 22px; border-radius: 6px; background: var(--ink); box-shadow: inset 0 0 0 5px var(--ink), inset 0 0 0 7px var(--alert); margin-bottom: 6px; }
h2 { margin: 0; font-size: 20px; font-weight: 600; }
p { margin: 0 0 8px; color: var(--ink-2); font-size: 12.5px; }
input { height: 38px; border: 1px solid var(--line); border-radius: 8px; padding: 0 12px; font: inherit; font-size: 14px; outline: none; }
input:focus { border-color: var(--ink); }
.err { color: var(--alert); font-size: 12px; }
button { height: 38px; border-radius: 8px; border: 1px solid var(--ink); background: var(--ink); color: var(--bg); cursor: pointer; font-size: 13.5px; }
button:disabled { opacity: .35; cursor: not-allowed; }
</style>
