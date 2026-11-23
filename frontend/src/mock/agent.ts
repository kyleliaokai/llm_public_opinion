// 智能体工作台的演示剧本：按 Dify Chatflow 的流式事件（node_started / node_finished / message）编排。
// 数字取自真实快照或已标注的模拟声量；Dify 接口就绪后由真实流替换。
import type { Block } from '@/components/common/RichBlocks.vue'
export const STAGES = [
  { key: 'dispatch', name: '数据调度', desc: '按病种、地区和时间检索，清洗去重与时空对齐' },
  { key: 'clue', name: '线索发现', desc: '识别声量突增与症状聚集，抽取事件并核对时空信息' },
  { key: 'risk', name: '风险研判', desc: '大模型理解舆情语义，领域小模型预测趋势，结合监测数据核验' },
  { key: 'strategy', name: '策略推荐', desc: '检索相似疫情与处置经验，匹配适用条件' },
  { key: 'report', name: '报告生成', desc: '结论关联数据、模型与案例' },
] as const

export interface StepLog { stage: number; text: string; ms: number }
export interface Citation { id: number; kind: '判真样本' | '声量统计' | '预警模型' | '知识库'; title: string; meta: string; source: 'real' | 'mock' }
export interface Scenario { match: RegExp; title: string; steps: StepLog[]; blocks: Block[]; citations: Citation[] }

const CHIK: Scenario = {
  match: /基孔肯雅|广东|佛山/,
  title: '广东基孔肯雅热风险研判',
  steps: [
    { stage: 0, text: '检索判真样本：广东省 · 基孔肯雅热 · 2025-06-15 至 2025-08-15，命中 2,595 条', ms: 900 },
    { stage: 0, text: '读取天级声量（模拟）并按周对齐，去除重复转发 312 条', ms: 700 },
    { stage: 1, text: '7 月 18 日起声量突增：较趋势基线 +199%，z = 40.1', ms: 900 },
    { stage: 1, text: '症状聚集：发热 41%、关节痛 27%、皮疹 18%（样本内提及率）', ms: 700 },
    { stage: 2, text: '语义理解：讨论集中在佛山顺德、南海，主题为病例通报与灭蚊', ms: 1000 },
    { stage: 2, text: '趋势模型：未来 2 周声量维持高位，第 3 周起回落', ms: 800 },
    { stage: 2, text: '核验：样本中官方口径“佛山 5 区累计报告超过 4000 例”与声量峰值时间一致', ms: 700 },
    { stage: 3, text: '检索领域知识库处置案例：2014 年广东登革热（伊蚊传播、城市社区暴发）相似度 0.82', ms: 900 },
    { stage: 4, text: '生成研判结论与策略建议，关联 4 条依据', ms: 800 },
  ],
  blocks: [
    { type: 'h', text: '研判结论' },
    { type: 'risk', level: '高', title: '广东省基孔肯雅热舆情处于暴发期，建议优先处置', metrics: [{ label: '声量增幅', value: '+199%' }, { label: '突增显著性', value: 'z = 40.1' }, { label: '持续周数', value: '4 周' }] },
    { type: 'p', text: '7 月 18 日起，广东基孔肯雅热相关讨论集中出现，并在一周内升至趋势基线的约 3 倍[2]。讨论以佛山多区病例通报和灭蚊防蚊为主，官方口径“佛山 5 区累计报告超过 4000 例”与声量峰值时间吻合[1]。' },
    { type: 'chart', chart: { type: 'line', title: '广东省基孔肯雅热周声量（模拟）', unit: ' 条', x: ['06-02', '06-09', '06-16', '06-23', '06-30', '07-07', '07-14', '07-21', '07-28', '08-04', '08-11', '08-18', '08-25'], series: [{ name: '周声量', data: [349, 336, 337, 345, 351, 397, 1216, 4093, 4066, 3641, 4198, 1968, 3319] }] } },
    { type: 'h', text: '依据' },
    { type: 'list', items: ['判真样本中“发热、关节痛、皮疹”三联症状提及率明显高于其他省份[1]', '声量突增检测：近 7 日均值较 28 日趋势外推值高 199%，z = 40.1[2]', '与知识库中 2014 年广东登革热处置案例的传播媒介、城市社区特征高度相似[3]'] },
    { type: 'h', text: '建议措施' },
    { type: 'list', ordered: true, items: ['**媒介控制**：在顺德、南海等讨论密集区开展清积水、灭成蚊的集中行动', '**发布口径**：统一发布病例数、症状识别和就医指引，回应“无疫苗无特效药”相关焦虑[4]', '**跨区预警**：向云南、广西等伊蚊活跃省份推送关注提示，监测输入病例', '**持续监测**：每日跟踪声量与症状提及率，回落至基线 1.5 倍以下再解除关注'] },
    { type: 'p', muted: true, text: '声量为模拟数据（天级声量表待接入）；样本、症状提及率来自判真样本库；处置案例与指南来自领域知识库。' },
  ],
  citations: [
    { id: 1, kind: '判真样本', title: '【#防范基孔肯雅热灭蚊防蚊是关键#】佛山市5个区已累计报告基孔肯雅热确诊病例超过4000例', meta: '新浪微博 · 广东省 · 2025-07-26', source: 'real' },
    { id: 2, kind: '声量统计', title: '广东省基孔肯雅热天级声量与突增检测', meta: '近 7 日 vs 前 28 日趋势外推', source: 'mock' },
    { id: 3, kind: '知识库', title: '2014 年广东登革热疫情处置总结', meta: '领域知识库 · 处置案例 · 相似度 0.82', source: 'mock' },
    { id: 4, kind: '知识库', title: '基孔肯雅热防控技术指南（媒介控制与健康教育）', meta: '领域知识库', source: 'mock' },
  ],
}

// 数字由 utils/volumeForecast.ts 对全球流感周声量计算得到，与预警预测页（全球 · 流感）一致。
const FLU: Scenario = {
  match: /流感|四周|未来|预测|准/,
  title: '全球流感舆情声量未来四周走势',
  steps: [
    { stage: 0, text: '检索全球流感判真舆情天级声量，按周汇总：2025-W02 至 2026-W36，共 87 个完整周', ms: 800 },
    { stage: 1, text: '最近一周（2026-W36）声量 16,788 条，较上周 +13.1%；近 8 周在 1.1 万–1.7 万之间波动', ms: 800 },
    { stage: 2, text: '计算分级线：关注线（历史 P75）33,307 条，预警线（P90）39,311 条', ms: 700 },
    { stage: 2, text: '声量趋势模型预测 W37–W40：16,383、16,773、17,112、17,405 条，均为常态', ms: 900 },
    { stage: 2, text: '回测：提前 1 周平均误差 11.8%，提前 4 周 30.1%', ms: 700 },
    { stage: 3, text: '检索领域知识库：流感诊疗方案、2025–2026 年冬春季流感高峰应对案例', ms: 800 },
    { stage: 4, text: '生成走势判断与建议', ms: 600 },
  ],
  blocks: [
    { type: 'h', text: '结论' },
    { type: 'risk', level: '常态', title: '全球流感舆情声量未来 4 周预计小幅上升，仍处常态，距关注线约一半', metrics: [{ label: '本周声量', value: '16,788 条' }, { label: '较上周', value: '+13.1%' }, { label: '预警线', value: '39,311 条' }, { label: '4 周最高预测', value: '17,405 条' }] },
    { type: 'chart', chart: { type: 'line', title: '全球流感舆情周声量：近 14 周与 1–4 周预测（条，模拟）', unit: ' 条', threshold: 39311,
      x: ['W23', 'W24', 'W25', 'W26', 'W27', 'W28', 'W29', 'W30', 'W31', 'W32', 'W33', 'W34', 'W35', 'W36', 'W37', 'W38', 'W39', 'W40'],
      series: [
        { name: '实际', data: [19776, 19013, 18215, 17083, 15776, 11405, 10956, 13647, 11307, 10971, 13650, 17130, 14847, 16788, NaN, NaN, NaN, NaN] },
        { name: '预测', data: [NaN, NaN, NaN, NaN, NaN, NaN, NaN, NaN, NaN, NaN, NaN, NaN, NaN, 16788, 16383, 16773, 17112, 17405] },
      ] } },
    { type: 'p', text: '8 月以来流感讨论随开学季回升，最近一周 16,788 条，较上周增长 13.1%[1]。按声量趋势模型，未来 4 周将缓慢上升至约 1.7 万条，仍低于关注线 33,307 条[2]。该模型提前 1 周预测的平均误差为 11.8%[2]。' },
    { type: 'h', text: '建议' },
    { type: 'list', ordered: true, items: ['入冬前开展重点人群流感疫苗接种动员，提前发布接种指引[3]', '学校、托幼机构加强晨午检，出现聚集性发热及时报告', '若周声量连续 2 周超过关注线，自动升级为“关注”并生成策略应对报告'] },
  ],
  citations: [
    { id: 1, kind: '声量统计', title: '全球流感判真舆情周声量', meta: '天级声量按周汇总 · 87 周', source: 'mock' },
    { id: 2, kind: '预警模型', title: '声量趋势模型 vol-ets-v1：1–4 周预测与回测', meta: '关注线 P75 · 预警线 P90', source: 'mock' },
    { id: 3, kind: '知识库', title: '2025–2026 年冬春季流感高峰应对', meta: '领域知识库 · 处置案例', source: 'mock' },
  ],
}

const BRIEF: Scenario = {
  match: /.*/,
  title: '全球舆情态势简报',
  steps: [
    { stage: 0, text: '汇总近 30 天全球声量（模拟）：75 个国家/地区，20 种病原', ms: 800 },
    { stage: 0, text: '读取判真样本：国内 54,480 条、国外 54,013 条（数据截至 2026-09-11）', ms: 600 },
    { stage: 1, text: '突增检测：巴西基孔肯雅热 +59%、巴西禽流感 +57%', ms: 900 },
    { stage: 2, text: '声量预警：黄热病处于预警；登革热、肠道病毒处于关注，登革热预计 4 周内进入预警', ms: 800 },
    { stage: 3, text: '匹配策略：输入性虫媒传染病口岸提示', ms: 700 },
    { stage: 4, text: '生成简报', ms: 600 },
  ],
  blocks: [
    { type: 'h', text: '本期概况' },
    { type: 'p', text: '近 30 天全球舆情声量 **88.4 万条**，较上期增长 23.3%[1]。巴西、中国、美国位列前三。国内判真样本以流感、新冠、基孔肯雅热讨论为主[2]。' },
    { type: 'chart', chart: { type: 'bar', title: '声量前 6 位国家（万条，模拟）', unit: ' 万', x: ['巴西', '中国', '美国', '印度', '印尼', '澳大利亚'], series: [{ name: '声量', data: [14.0, 9.0, 4.3, 3.8, 3.1, 2.3] }] } },
    { type: 'h', text: '需要关注' },
    { type: 'list', items: ['黄热病声量超过预警线，登革热、肠道病毒处于关注，其中登革热预计 4 周内进入预警[3]', '巴西基孔肯雅热与禽流感讨论同时上升，多地开展灭蚊作业[1]'] },
    { type: 'h', text: '建议' },
    { type: 'list', ordered: true, items: ['对来自南美、非洲黄热病和登革热流行区的入境人员加强健康提示', '保持对虫媒传染病声量的周度跟踪，登革热一旦进入预警即生成策略应对报告'] },
  ],
  citations: [
    { id: 1, kind: '声量统计', title: '全球天级声量汇总（近 30 天）', meta: '75 个国家/地区', source: 'mock' },
    { id: 2, kind: '判真样本', title: '国内外判真样本库', meta: '108,493 条', source: 'real' },
    { id: 3, kind: '预警模型', title: '各病原声量分级预警', meta: '声量趋势模型 vol-ets-v1', source: 'mock' },
  ],
}

export const SCENARIOS = [CHIK, FLU, BRIEF]
export const pickScenario = (q: string) => SCENARIOS.find((s) => s.match.test(q)) ?? BRIEF

export const QUICK = ['生成本周全球舆情态势简报', '研判广东基孔肯雅热的风险', '全球流感舆情声量未来四周走势如何？', '哪些病原的声量正在接近预警线？']

export const HISTORY = [
  { id: 'c1', title: '广东基孔肯雅热风险研判', time: '昨天 16:20' },
  { id: 'c2', title: '全球舆情态势简报（第 37 周）', time: '09-12' },
  { id: 'c3', title: '巴西禽流感讨论上升的原因', time: '09-10' },
  { id: 'c4', title: '全球流感舆情声量未来四周走势', time: '09-08' },
]
