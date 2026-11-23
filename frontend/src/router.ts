import { createRouter, createWebHistory, type RouteRecordRaw } from 'vue-router'

export const routes: RouteRecordRaw[] = [
  { path: '/', redirect: '/overview' },
  { path: '/overview', name: 'overview', component: () => import('./views/overview/OverviewView.vue'), meta: { title: '全球态势', filters: true } },
  { path: '/ingest', component: () => import('./views/ingest/IngestView.vue'), meta: { title: '数据接入' } },
  { path: '/veracity', component: () => import('./views/veracity/VeracityView.vue'), meta: { title: '真伪与线索', filters: true } },
  { path: '/warning', component: () => import('./views/warning/WarningView.vue'), meta: { title: '预警预测' } },
  { path: '/agent', component: () => import('./views/agent/AgentView.vue'), meta: { title: '智能体工作台', filters: true } },
  { path: '/reports', component: () => import('./views/reports/ReportsView.vue'), meta: { title: '报告中心' } },
  { path: '/reports/:id', component: () => import('./views/reports/ReportReader.vue'), meta: { title: '报告阅读', nav: '/reports' } },
  { path: '/resources/knowledge', component: () => import('./views/resources/KnowledgeView.vue'), meta: { title: '领域知识库' } },
  { path: '/resources/models', component: () => import('./views/resources/ModelsView.vue'), meta: { title: '预测模型池' } },
  { path: '/resources/cases', component: () => import('./views/resources/CasesView.vue'), meta: { title: '历史案例与策略库' } },
  { path: '/login', component: () => import('./views/LoginView.vue'), meta: { title: '登录', bare: true } },
  { path: '/bigscreen', component: () => import('./views/overview/BigScreenView.vue'), meta: { title: '大屏', bare: true } },
  { path: '/:pathMatch(.*)*', redirect: '/overview' },
]

export const router = createRouter({ history: createWebHistory(), routes })
