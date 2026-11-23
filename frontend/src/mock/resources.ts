// 支撑资源（领域知识库 / 预测模型池 / 历史案例与策略库）的模拟数据。南方 ILI 两个模型的指标来自真实回测。
import { backtest, latestForecast } from './warning'

export const KB_CATEGORIES = ['防控指南', '诊疗方案', '病原知识', '政策文件', '研究文献'] as const
export interface Doc { id: string; title: string; cat: (typeof KB_CATEGORIES)[number]; pathogens: string[]; org: string; updated: string; chunks: number; cited: number; excerpt: string }
export const DOCS: Doc[] = [
  { id: 'd1', title: '基孔肯雅热防控技术指南', cat: '防控指南', pathogens: ['基孔肯雅热'], org: '国家疾控局', updated: '2025-07-28', chunks: 86, cited: 23,
    excerpt: '基孔肯雅热主要通过伊蚊叮咬传播。防控以媒介控制为核心：清除积水、杀灭成蚊、防止叮咬。出现发热、关节痛、皮疹并有流行区旅行史者应及时就医。' },
  { id: 'd2', title: '登革热诊疗方案（2024 年版）', cat: '诊疗方案', pathogens: ['登革热'], org: '国家卫生健康委', updated: '2024-06-12', chunks: 64, cited: 11,
    excerpt: '登革热临床表现为发热、头痛、肌肉关节痛、皮疹等，重症可出现出血和休克。早期识别预警指征对降低病死率至关重要。' },
  { id: 'd3', title: '流行性感冒诊疗方案（2025 年版）', cat: '诊疗方案', pathogens: ['流感'], org: '国家卫生健康委', updated: '2025-10-15', chunks: 72, cited: 31,
    excerpt: '流感季节应加强重点人群疫苗接种。高危人群出现流感样症状，应尽早使用抗病毒药物，不必等待病原学检测结果。' },
  { id: 'd4', title: '人感染禽流感防控方案', cat: '防控指南', pathogens: ['禽流感'], org: '国家疾控局', updated: '2025-03-02', chunks: 58, cited: 7,
    excerpt: '加强活禽市场管理与环境监测，对禽类密切接触人员开展健康监测。发现聚集性病例时立即开展流行病学调查。' },
  { id: 'd5', title: '呼吸道合胞病毒感染诊疗指南', cat: '诊疗方案', pathogens: ['呼吸道合胞病毒'], org: '中华医学会', updated: '2024-11-20', chunks: 41, cited: 5,
    excerpt: 'RSV 是婴幼儿下呼吸道感染的主要病原，老年人和基础疾病患者同样为高危人群。' },
  { id: 'd6', title: '新型冠状病毒变异株 NB.1.8.1 风险评估', cat: '病原知识', pathogens: ['新冠'], org: '中国疾控中心', updated: '2025-05-30', chunks: 23, cited: 14,
    excerpt: '现有证据显示 NB.1.8.1 致病力和重症率与既往流行株相比无显著变化，现有检测手段仍然有效。' },
  { id: 'd7', title: '突发公共卫生事件舆情应对工作规范', cat: '政策文件', pathogens: [], org: '国家卫生健康委', updated: '2023-09-01', chunks: 39, cited: 19,
    excerpt: '舆情应对坚持及时、准确、公开原则。重大事件应在 5 小时内发布权威信息，24 小时内举行新闻发布会。' },
  { id: 'd8', title: '基于社交媒体的传染病早期预警方法综述', cat: '研究文献', pathogens: ['流感', '新冠'], org: '中华流行病学杂志', updated: '2024-02-18', chunks: 52, cited: 9,
    excerpt: '社交媒体讨论量与流感样病例监测数据存在 1–2 周的领先关系，结合临床数据可提高短期预测准确度。' },
  { id: 'd9', title: '伊蚊媒介监测与控制技术方案', cat: '防控指南', pathogens: ['登革热', '基孔肯雅热', '寨卡'], org: '中国疾控中心', updated: '2025-04-10', chunks: 47, cited: 12,
    excerpt: '布雷图指数大于 20 时应开展应急灭蚊；城市社区以清除小型积水容器为重点。' },
]

export interface Model { id: string; name: string; disease: string; region: string; indicator: string; version: string; status: 'online' | 'training' | 'todo'; mae1: number | null; horizon: string; inputs: string[]; real: boolean; next?: string }
export function models(): Model[] {
  const bt = backtest('South')
  const v = latestForecast('South', 'clinical_opinion')[0]?.model_version ?? '—'
  return [
    { id: 'm1', name: '南方 ILI · 临床 + 舆情', disease: '流感', region: '南方 15 省', indicator: 'ILI 占比', version: v, status: 'online', mae1: bt.clinical_opinion?.[0]?.mae ?? null, horizon: '1–4 周', inputs: ['ILI 监测', '判真舆情'], real: true },
    { id: 'm2', name: '南方 ILI · 仅临床', disease: '流感', region: '南方 15 省', indicator: 'ILI 占比', version: v, status: 'online', mae1: bt.clinical?.[0]?.mae ?? null, horizon: '1–4 周', inputs: ['ILI 监测'], real: true },
    { id: 'm3', name: '北方 ILI · 临床 + 舆情', disease: '流感', region: '北方 16 省', indicator: 'ILI 占比', version: '—', status: 'todo', mae1: null, horizon: '1–4 周', inputs: ['ILI 监测', '判真舆情'], real: false, next: '等待北方哨点数据接入' },
    { id: 'm4', name: '新冠阳性率预测', disease: '新冠', region: '全国', indicator: '核酸阳性率', version: 'covid-pos-v0.4', status: 'online', mae1: 1.12, horizon: '1–2 周', inputs: ['哨点阳性率', '判真舆情', '搜索指数'], real: false },
    { id: 'm5', name: '基孔肯雅热声量预测', disease: '基孔肯雅热', region: '广东', indicator: '周声量', version: 'chik-vol-v0.1', status: 'training', mae1: null, horizon: '1–3 周', inputs: ['判真舆情', '气象', '布雷图指数'], real: false, next: '预计 12 月上线' },
    { id: 'm6', name: 'RSV 住院预测', disease: '呼吸道合胞病毒', region: '全国', indicator: '住院病例数', version: '—', status: 'todo', mae1: null, horizon: '1–4 周', inputs: ['哨点医院', '判真舆情'], real: false, next: '需求评审中' },
  ]
}

export interface Case { id: string; title: string; pathogen: string; region: string; period: string; scale: string; measures: string[]; outcome: string; tags: string[] }
export const CASES: Case[] = [
  { id: 'k1', title: '广东登革热暴发', pathogen: '登革热', region: '广东', period: '2014 年 7–11 月', scale: '报告病例超过 4 万例',
    measures: ['全市爱国卫生运动清积水', '社区蚊媒密度每日监测', '医疗机构发热病人登革热筛查', '每日发布疫情与防蚊指引'], outcome: '11 月起病例显著下降，未出现持续本地传播', tags: ['伊蚊传播', '城市社区', '输入引发本地传播'] },
  { id: 'k2', title: '佛山基孔肯雅热本地疫情', pathogen: '基孔肯雅热', region: '广东佛山', period: '2025 年 7–9 月', scale: '5 区累计报告超过 4000 例',
    measures: ['重点区域应急灭蚊', '病例防蚊隔离', '统一发布病例数与就医指引', '跨省推送风险提示'], outcome: '8 月下旬起新增病例回落', tags: ['伊蚊传播', '城市社区', '新发输入'] },
  { id: 'k3', title: '冬春季流感高峰应对', pathogen: '流感', region: '南方', period: '2025 年 12 月–2026 年 1 月', scale: 'ILI 占比峰值 54.5%',
    measures: ['学校晨午检与停课标准', '重点人群疫苗接种动员', '发热门诊扩容', '抗病毒药物储备'], outcome: '6 周后回落至阈值以下', tags: ['季节性', '学校聚集', '呼吸道'] },
  { id: 'k4', title: '新冠 NB.1.8.1 波次', pathogen: '新冠', region: '全国', period: '2025 年 5–6 月', scale: '多数省份 5 月下旬达峰',
    measures: ['权威发布致病力评估', '重点人群加强免疫', '养老机构健康监测'], outcome: '未出现医疗资源紧张，舆情平稳', tags: ['变异株', '呼吸道', '舆情引导'] },
]

export interface Strategy { name: string; when: string; pathogens: string[]; evidence: string }
export const STRATEGIES: Strategy[] = [
  { name: '媒介控制应急行动', when: '伊蚊传播病原出现本地病例，布雷图指数 > 20', pathogens: ['登革热', '基孔肯雅热'], evidence: '案例 k1、k2' },
  { name: '统一权威发布', when: '声量突增且判假率 > 10%，或出现“无疫苗无特效药”类焦虑', pathogens: ['全部'], evidence: '工作规范 d7、案例 k4' },
  { name: '学校晨午检强化', when: 'ILI 预测连续 2 周超过阈值，或学校聚集性发热', pathogens: ['流感', '新冠'], evidence: '案例 k3' },
  { name: '跨区风险提示', when: '相邻省份或口岸来源国出现显著突增', pathogens: ['全部'], evidence: '案例 k2' },
  { name: '重点人群疫苗接种动员', when: '季节性高峰前 4–6 周', pathogens: ['流感', '新冠'], evidence: '诊疗方案 d3' },
]
