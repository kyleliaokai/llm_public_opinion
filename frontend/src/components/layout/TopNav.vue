<script setup lang="ts">
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import { useAppStore } from '@/stores/app'

defineProps<{ asOf: string | null }>()
const route = useRoute()
const app = useAppStore()

const items = [
  { to: '/overview', label: '全球态势' },
  { to: '/ingest', label: '数据接入' },
  { to: '/veracity', label: '真伪与线索' },
  { to: '/warning', label: '预警预测' },
  { to: '/agent', label: '智能体工作台' },
  { to: '/reports', label: '报告中心' },
]
const resources = [
  { to: '/resources/knowledge', label: '领域知识库' },
  { to: '/resources/models', label: '预测模型池' },
  { to: '/resources/cases', label: '历史案例与策略库' },
]
const query = computed(() => route.query)
const onResources = computed(() => route.path.startsWith('/resources'))
const isOverview = computed(() => route.path === '/overview')
</script>

<template>
  <header class="topnav">
    <router-link class="brand" :to="{ path: '/overview', query }">
      <span class="mark" aria-hidden="true"></span>
      <span class="brand-text"><b>舆情多智能体研判平台</b><small>PUBLIC OPINION INTELLIGENCE</small></span>
    </router-link>
    <nav class="nav">
      <router-link v-for="it in items" :key="it.to" :to="{ path: it.to, query }" class="nav-item"
        :class="{ on: route.path === it.to || route.meta.nav === it.to }">{{ it.label }}</router-link>
      <el-dropdown trigger="hover" placement="bottom-start">
        <span class="nav-item" :class="{ on: onResources }">支撑资源 ▾</span>
        <template #dropdown>
          <el-dropdown-menu>
            <el-dropdown-item v-for="r in resources" :key="r.to">
              <router-link :to="{ path: r.to, query }">{{ r.label }}</router-link>
            </el-dropdown-item>
          </el-dropdown-menu>
        </template>
      </el-dropdown>
    </nav>
    <div class="right">
      <span class="as-of num">数据截至 {{ asOf ?? '—' }}</span>
      <button class="ghost" :class="{ active: app.demoMode }" @click="app.toggleDemo()">
        演示模式{{ app.demoMode ? '·开' : '' }}
      </button>
      <router-link v-if="isOverview" :to="{ path: '/bigscreen', query }" class="solid">大屏</router-link>
      <el-dropdown trigger="click">
        <span class="user">王研究员</span>
        <template #dropdown>
          <el-dropdown-menu>
            <el-dropdown-item disabled>管理员</el-dropdown-item>
            <el-dropdown-item divided><router-link to="/login">退出登录</router-link></el-dropdown-item>
          </el-dropdown-menu>
        </template>
      </el-dropdown>
    </div>
  </header>
</template>

<style scoped>
.topnav { display: flex; align-items: center; gap: 28px; height: 56px; padding: 0 20px; border-bottom: 1px solid var(--line); background: var(--bg); }
.brand { display: flex; align-items: center; gap: 10px; }
.mark { width: 22px; height: 22px; border-radius: 6px; background: var(--ink); box-shadow: inset 0 0 0 5px var(--ink), inset 0 0 0 7px var(--alert); }
.brand-text b { display: block; font-size: 14px; letter-spacing: .5px; }
.brand-text small { display: block; font-size: 8.5px; letter-spacing: 1.6px; color: var(--ink-3); }
.nav { display: flex; align-items: stretch; gap: 2px; flex: 1; height: 100%; }
.nav-item { display: flex; align-items: center; padding: 0 12px; color: var(--ink-2); cursor: pointer; height: 56px; outline: none; }
.nav-item:hover { color: var(--ink); }
.nav-item.on { color: var(--ink); font-weight: 600; box-shadow: inset 0 -2px 0 var(--ink); }
.right { display: flex; align-items: center; gap: 10px; }
.as-of { color: var(--ink-2); font-size: 12px; }
.ghost, .solid { height: 28px; padding: 0 10px; border-radius: 6px; font-size: 12px; cursor: pointer; }
.ghost { border: 1px solid var(--line); background: var(--bg); color: var(--ink); }
.ghost.active { border-color: var(--ink); }
.solid { border: 1px solid var(--ink); background: var(--ink); color: #fff; display: inline-flex; align-items: center; }
.user { font-size: 12.5px; color: var(--ink); cursor: pointer; padding: 4px 8px; border-left: 1px solid var(--line); outline: none; }
.solid:disabled { opacity: .45; cursor: not-allowed; }
</style>
