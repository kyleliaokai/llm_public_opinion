import { createRouter, createWebHistory, type RouteRecordRaw } from 'vue-router'

const Placeholder = () => import('./views/PlaceholderView.vue')

export const routes: RouteRecordRaw[] = [
  { path: '/', redirect: '/overview' },
  { path: '/overview', name: 'overview', component: () => import('./views/overview/OverviewView.vue'), meta: { title: '全球态势', filters: true } },
  { path: '/ingest', component: Placeholder, meta: { title: '数据接入', milestone: 'M2' } },
  { path: '/veracity', component: Placeholder, meta: { title: '真伪与线索', milestone: 'M3' } },
  { path: '/warning', component: Placeholder, meta: { title: '预警预测', milestone: 'M2' } },
  { path: '/agent', component: Placeholder, meta: { title: '智能体工作台', milestone: 'M4' } },
  { path: '/reports', component: Placeholder, meta: { title: '报告中心', milestone: 'M4' } },
  { path: '/resources/knowledge', component: Placeholder, meta: { title: '领域知识库', milestone: 'M5' } },
  { path: '/resources/models', component: Placeholder, meta: { title: '预测模型池', milestone: 'M5' } },
  { path: '/resources/cases', component: Placeholder, meta: { title: '历史案例与策略库', milestone: 'M5' } },
  { path: '/:pathMatch(.*)*', redirect: '/overview' },
]

export const router = createRouter({ history: createWebHistory(), routes })
