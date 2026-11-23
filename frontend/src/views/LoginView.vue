<script setup lang="ts">
import { ElMessage } from 'element-plus'
import { reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import WorldDotMap from '@/components/maps/WorldDotMap.vue'

const router = useRouter()
const form = reactive({ user: '', pass: '' })
const err = ref('')
function login() {
  if (!form.user || !form.pass) { err.value = '请输入账号和密码'; return }
  err.value = ''
  ElMessage.success(`欢迎回来，${form.user}`)
  router.push('/overview')
}
</script>

<template>
  <div class="login">
    <section class="brand">
      <div class="logo"><span class="mark"></span><b>舆情多智能体研判平台</b></div>
      <div class="map"><WorldDotMap :items="[]" :max="0" :selected="null" /></div>
      <div class="claim">
        <h1>从全球舆情里，<br />更早看见传染病风险。</h1>
        <p>数据调度、线索发现、风险研判、策略推荐、报告生成，五个智能体协同完成。</p>
      </div>
      <small class="foot">课题一 系统原型</small>
    </section>
    <section class="form">
      <form @submit.prevent="login">
        <h2>登录</h2>
        <label>账号<input v-model="form.user" autocomplete="username" placeholder="工号或邮箱" /></label>
        <label>密码<input v-model="form.pass" type="password" autocomplete="current-password" placeholder="请输入密码" /></label>
        <p v-if="err" class="err">{{ err }}</p>
        <button type="submit">登录</button>
        <div class="alt">
          <a @click="router.push('/overview?')">以演示账号进入</a>
          <span>忘记密码请联系管理员</span>
        </div>
      </form>
    </section>
  </div>
</template>

<style scoped>
.login { display: grid; grid-template-columns: 1.35fr 1fr; min-height: 100vh; }
.brand { position: relative; border-right: 1px solid var(--line); padding: 36px 48px; display: flex; flex-direction: column; overflow: hidden; }
.logo { display: flex; align-items: center; gap: 10px; font-size: 15px; }
.mark { width: 24px; height: 24px; border-radius: 6px; background: var(--ink); box-shadow: inset 0 0 0 5px var(--ink), inset 0 0 0 7px var(--alert); }
.map { margin: 48px -20px 0; opacity: .9; }
.map :deep(.legend) { display: none; }
.claim h1 { font-size: 34px; line-height: 1.35; font-weight: 600; margin: 28px 0 10px; letter-spacing: .5px; }
.claim p { color: var(--ink-2); margin: 0; max-width: 520px; }
.foot { margin-top: auto; color: var(--ink-3); font-size: 12px; }
.form { display: flex; align-items: center; justify-content: center; }
form { width: 340px; display: flex; flex-direction: column; gap: 14px; }
form h2 { font-size: 22px; margin: 0 0 8px; }
label { display: flex; flex-direction: column; gap: 6px; font-size: 12.5px; color: var(--ink-2); }
input { height: 40px; border: 1px solid var(--line); border-radius: 8px; padding: 0 12px; font: inherit; font-size: 14px; outline: none; }
input:focus { border-color: var(--ink); }
.err { margin: 0; color: var(--alert); font-size: 12.5px; }
button { height: 42px; border: none; border-radius: 8px; background: var(--ink); color: #fff; font-size: 14px; cursor: pointer; margin-top: 4px; }
button:focus-visible, input:focus-visible { outline: 2px solid var(--primary); outline-offset: 2px; }
.alt { display: flex; justify-content: space-between; font-size: 12px; color: var(--ink-3); }
.alt a { color: var(--ink); cursor: pointer; }
</style>
