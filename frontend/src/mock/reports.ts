// 报告中心的模拟数据。报告正文由 Dify Workflow 输出 report_markdown，这里用已结构化的块代替。
import type { Block } from '@/components/common/RichBlocks.vue'
import { SCENARIOS } from './agent'

export type ReportType = 'situation' | 'strategy'
export const TYPE_NAME: Record<ReportType, string> = { situation: '态势分析报告', strategy: '策略应对报告' }
export type Status = 'success' | 'running' | 'failed'
export const STATUS_NAME: Record<Status, string> = { success: '已完成', running: '生成中', failed: '失败' }
export type Origin = 'schedule' | 'manual' | 'chat'
export const ORIGIN_NAME: Record<Origin, string> = { schedule: '定时', manual: '手动', chat: '对话转存' }

export interface Report {
  id: string; title: string; type: ReportType; period: [string, string]; pathogens: string[]; region: string
  status: Status; origin: Origin; created: string; risk: '常态' | '关注' | '预警' | '高' | null; summary: string
  reviewed: boolean; reviewer?: string; review_note?: string; run_id: string; duration_s: number; tokens: number; error?: string
}

export const REPORTS: Report[] = [
  { id: 'r12', title: '全球舆情态势周报（2026 年第 37 周）', type: 'situation', period: ['2026-09-05', '2026-09-11'], pathogens: [], region: '全球',
    status: 'success', origin: 'schedule', created: '2026-09-12 08:00', risk: '关注', summary: '黄热病声量处于预警，登革热、肠道病毒处于关注；巴西基孔肯雅热与禽流感讨论上升。',
    reviewed: true, reviewer: '王研究员', review_note: '结论与本周会商意见一致，可下发。', run_id: 'wf-7f3a91c2', duration_s: 84, tokens: 18420 },
  { id: 'r11', title: '广东基孔肯雅热风险研判', type: 'strategy', period: ['2025-07-01', '2025-08-15'], pathogens: ['基孔肯雅热'], region: '中国 / 广东省',
    status: 'success', origin: 'chat', created: '2026-09-11 16:20', risk: '高', summary: '7 月 18 日起声量突增 +199%，建议媒介控制、统一发布口径并向伊蚊活跃省份推送提示。',
    reviewed: false, run_id: 'chat-2c81d0ab', duration_s: 41, tokens: 9630 },
  { id: 'r10', title: '全球流感舆情声量趋势与应对建议', type: 'strategy', period: ['2026-08-01', '2026-09-06'], pathogens: ['流感'], region: '全球',
    status: 'success', origin: 'manual', created: '2026-09-10 10:05', risk: '常态', summary: '周声量 16,788 条、较上周 +13.1%，未来 4 周预计缓慢上升仍属常态；建议入冬前开展疫苗接种动员。',
    reviewed: true, reviewer: '李主任', review_note: '补充学校晨检数据后再发。', run_id: 'wf-51be2d07', duration_s: 67, tokens: 14210 },
  { id: 'r09', title: '全球舆情态势周报（2026 年第 36 周）', type: 'situation', period: ['2026-08-29', '2026-09-04'], pathogens: [], region: '全球',
    status: 'success', origin: 'schedule', created: '2026-09-05 08:00', risk: '常态', summary: '声量整体平稳，美国新冠讨论小幅回落。', reviewed: true, reviewer: '王研究员', review_note: '同意。', run_id: 'wf-0d9c33e1', duration_s: 79, tokens: 17880 },
  { id: 'r08', title: '巴西虫媒传染病舆情专题', type: 'situation', period: ['2026-08-01', '2026-09-04'], pathogens: ['基孔肯雅热', '登革热'], region: '巴西',
    status: 'failed', origin: 'manual', created: '2026-09-04 15:42', risk: null, summary: '', reviewed: false, run_id: 'wf-9a07f6b4', duration_s: 900, tokens: 0, error: 'Dify 工作流执行超时（15 分钟），请检查知识库检索节点后重试。' },
  { id: 'r07', title: '全球舆情态势周报（2026 年第 35 周）', type: 'situation', period: ['2026-08-22', '2026-08-28'], pathogens: [], region: '全球',
    status: 'success', origin: 'schedule', created: '2026-08-29 08:00', risk: '常态', summary: '各病原声量处于季节性正常水平。', reviewed: true, reviewer: '王研究员', review_note: '同意。', run_id: 'wf-c4e2a8f0', duration_s: 81, tokens: 17520 },
  { id: 'r06', title: '新冠变异株 NB.1.8.1 舆情回顾', type: 'situation', period: ['2025-05-01', '2025-06-30'], pathogens: ['新冠'], region: '中国',
    status: 'success', origin: 'manual', created: '2026-08-20 11:30', risk: '关注', summary: '5 月下旬多数省份达峰后回落，致病力未见增强的官方口径传播较好。', reviewed: false, run_id: 'wf-3b7718de', duration_s: 72, tokens: 15340 },
]

const brief = SCENARIOS.find((s) => s.title.includes('全球'))!
const chik = SCENARIOS.find((s) => s.title.includes('基孔肯雅'))!
const flu = SCENARIOS.find((s) => s.title.includes('流感'))!

const weekly: Block[] = [
  { type: 'h', id: 's1', text: '一、总体态势' },
  ...brief.blocks.slice(1, 3),
  { type: 'table', columns: ['病原', '声量（万条）', '较上周', '主要国家/地区'], rows: [
    ['新冠', 8.3, '+4.1%', '美国、巴西、中国'], ['基孔肯雅热', 7.7, '+18.6%', '巴西、中国台湾、印度'], ['流感', 6.9, '+2.3%', '中国、美国'],
    ['呼吸道合胞病毒', 4.7, '−1.2%', '美国、巴西'], ['禽流感', 4.2, '+21.0%', '巴西、美国']] },
  { type: 'h', id: 's2', text: '二、重点关注' },
  { type: 'list', items: brief.blocks[4].type === 'list' ? (brief.blocks[4] as any).items : [] },
  { type: 'h', id: 's3', text: '三、声量预警预测' },
  ...flu.blocks.slice(1, 4),
  { type: 'h', id: 's4', text: '四、风险评估' },
  { type: 'p', text: '综合各病原声量分级与真伪判定结果，本周全球整体风险为**关注**：黄热病声量超过预警线，登革热接近预警线并预计 4 周内进入预警，其余病原处于季节性常态。' },
  { type: 'h', id: 's5', text: '五、建议' },
  ...brief.blocks.slice(-1),
  { type: 'p', muted: true, text: '本报告由舆情垂域大模型自动生成，经专家复核后下发。声量为模拟数据（天级声量表待接入）。' },
]

export function contentOf(r: Report): Block[] {
  if (r.id === 'r11') return chik.blocks.map((b, i) => (b.type === 'h' ? { ...b, id: `s${i}` } : b))
  if (r.id === 'r10') return flu.blocks.map((b, i) => (b.type === 'h' ? { ...b, id: `s${i}` } : b))
  return weekly
}

export interface Schedule { id: string; name: string; type: ReportType; cron: string; params: string; enabled: boolean; last: Status | null; lastAt: string | null; next: string }
export const SCHEDULES: Schedule[] = [
  { id: 's1', name: '全球舆情态势周报', type: 'situation', cron: '每周一 08:00', params: '全部病原 · 全球 · 上一完整周', enabled: true, last: 'success', lastAt: '2026-09-12 08:00', next: '2026-11-30 08:00' },
  { id: 's2', name: '国内呼吸道传染病日报', type: 'situation', cron: '每天 07:30', params: '流感、新冠、RSV、支原体 · 中国 · 昨日', enabled: true, last: 'success', lastAt: '2026-11-23 07:30', next: '2026-11-24 07:30' },
  { id: 's3', name: '流感舆情策略应对月报', type: 'strategy', cron: '每月 1 日 09:00', params: '流感 · 全球 · 上一完整月', enabled: true, last: 'success', lastAt: '2026-11-01 09:00', next: '2026-12-01 09:00' },
  { id: 's4', name: '虫媒传染病境外输入周报', type: 'strategy', cron: '每周五 17:00', params: '基孔肯雅热、登革热、寨卡 · 全球 · 近 7 天', enabled: false, last: 'failed', lastAt: '2026-09-04 17:00', next: '已停用' },
]
