// 真伪与线索页的模拟数据。样本原文取自真实判真样本快照；真伪标签、置信度、依据为模拟，
// 字段结构对应设计文档 §4.8 建议新建的 public_opinion_veracity_daily / _sample。
import samples from './snapshot/samples.json'
import sym from './snapshot/symptoms.json'

export type Label = 'true' | 'uncertain' | 'false'
export const LABEL_NAME: Record<Label, string> = { true: '判真', uncertain: '存疑', false: '判假' }
export const LABEL_COLOR: Record<Label, string> = { true: '#2B3A8C', uncertain: '#fab219', false: '#E5484D' }

export function rng(seed: number) {
  let a = seed >>> 0
  return () => {
    a = (a + 0x6d2b79f5) >>> 0
    let t = a
    t = Math.imul(t ^ (t >>> 15), t | 1)
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61)
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}
export function hashStr(s: string) {
  let h = 2166136261
  for (const ch of s) h = Math.imul(h ^ ch.charCodeAt(0), 16777619)
  return h >>> 0
}

const DISEASE = /流感|乙流|甲流|新冠|基孔肯雅|登革|疫情|病毒|发热|发烧|感染|疾控|确诊|病例|蚊|疫苗|covid|flu|influenza|dengue|chikungunya|vaccin|virus|outbreak|cases|rsv|hmpv/i
const RUMOR = /据说|网传|听说|朋友圈|震惊|紧急通知|速看|内部消息|秘方|特效/

export interface Sample {
  id: string; headline: string; source: string; place: string; pub_time: string; pathogen: string; scope: string
  label: Label; confidence: number; reasons: string[]; checks: { name: string; ok: boolean | null; detail: string }[]
}

export function judgeSamples(): Sample[] {
  return (samples as any[]).map((s) => {
    const r = rng(hashStr(s.id))
    const related = DISEASE.test(s.headline)
    const rumor = RUMOR.test(s.headline)
    let label: Label
    let reasons: string[]
    if (rumor) {
      label = 'uncertain'
      reasons = ['出现“网传/据说”等未经证实的表述', '未找到官方通报或权威媒体的相同说法', '建议人工复核或等待更多来源']
    } else if (!related) {
      label = r() < 0.55 ? 'false' : 'uncertain'
      reasons = label === 'false'
        ? ['正文与命中的病原关键词没有实质关联', `关键词“${s.pathogen_names[0]}”仅为偶然匹配`, '不计入该病原声量']
        : ['正文涉及健康话题，但未明确指向该病原', '缺少时间、地点等可核对的事件要素']
    } else {
      label = 'true'
      reasons = ['正文明确提及病原与症状/病例', '时间、地点信息可核对', r() < 0.5 ? '与同期官方通报口径一致' : '多个独立来源出现相似描述']
    }
    const confidence = label === 'true' ? 0.82 + r() * 0.16 : label === 'false' ? 0.7 + r() * 0.2 : 0.45 + r() * 0.2
    return {
      id: s.id, headline: s.headline, source: s.source, place: s.place, pub_time: s.pub_time, scope: s.scope,
      pathogen: s.pathogen_names[0], label, confidence, reasons,
      checks: [
        { name: '病原关键词', ok: related, detail: related ? `命中“${s.pathogen_names[0]}”相关表述` : '仅关键词偶然匹配' },
        { name: '时空信息', ok: label === 'true' ? true : label === 'false' ? false : null, detail: label === 'true' ? `${s.place}，${s.pub_time.slice(0, 10)}` : '缺少明确地点或时间' },
        { name: '声量与通报核验', ok: label === 'true' ? r() < 0.8 : null, detail: label === 'true' ? '同期该病原声量与官方通报趋势一致' : '无可对照的声量或通报' },
      ],
    }
  })
}

/** 汇总：根据当前筛选生成稳定的统计数字（模拟）。 */
export function summary(filterKey: string, days: number) {
  const r = rng(hashStr(filterKey))
  const daily = Array.from({ length: Math.min(days, 90) }, (_, i) => {
    const total = Math.round(9000 + 3000 * Math.sin(i / 9) + r() * 1800)
    const fr = 0.06 + 0.03 * r() + (i > 60 && i < 68 ? 0.05 : 0)
    const ur = 0.1 + 0.04 * r()
    const f = Math.round(total * fr)
    const u = Math.round(total * ur)
    return { total, true: total - f - u, uncertain: u, false: f }
  })
  const sum = daily.reduce((a, d) => ({ total: a.total + d.total, true: a.true + d.true, uncertain: a.uncertain + d.uncertain, false: a.false + d.false }),
    { total: 0, true: 0, uncertain: 0, false: 0 })
  const platforms = ['新浪微博', '今日头条', '抖音 APP', '微信公众号', '小红书 APP', '百度知道', 'Twitter', '快手 APP']
    .map((name, i) => ({ name, rate: 0.03 + r() * 0.12 + (i === 4 || i === 5 ? 0.05 : 0), n: Math.round(800 + r() * 20000) }))
    .sort((a, b) => b.rate - a.rate)
  const pathogens = ['基孔肯雅热', '新冠', '流感', '登革热', '呼吸道合胞病毒', '禽流感', '人偏肺病毒']
    .map((name) => ({ name, rate: 0.04 + r() * 0.1 })).sort((a, b) => b.rate - a.rate)
  return { daily, sum, platforms, pathogens }
}

export interface Lead {
  id: string; where: string; pathogen: string; ratio: number; z: number; since: string; symptoms: string[]; level: 'watch' | 'alert' | 'excluded'
  summary: string; evidence: string[]
}

export const LEADS: Lead[] = [
  { id: 'l1', where: '广东省', pathogen: '基孔肯雅热', ratio: 2.99, z: 40.1, since: '2025-07-19', symptoms: ['发热', '关节痛', '皮疹'], level: 'alert',
    summary: '7 月 18 日起广东基孔肯雅热相关讨论集中出现，佛山多区通报病例，声量较趋势基线高出近 2 倍。',
    evidence: ['【#防范基孔肯雅热灭蚊防蚊是关键#】佛山市5个区已累计报告基孔肯雅热确诊病例超过4000例', '近期基孔肯雅热的主要传播媒介是白纹伊蚊，佛山释放不咬人蚊子捕食咬人蚊子'] },
  { id: 'l2', where: '台湾省', pathogen: '基孔肯雅热', ratio: 3.64, z: 16.8, since: '2026-09-05', symptoms: [], level: 'excluded',
    summary: '这次突增由一篇与疫情无关的科技新闻触发：上游关键词匹配误把它标成基孔肯雅热。真伪研判判为假，已从线索中排除，不进入研判。',
    evidence: ['Anthropic: Yapay Zeka Biyolojik Silah Araştırmalarına Destek Mi Verdi?'] },
  { id: 'l3', where: '安徽省', pathogen: '流感', ratio: 2.34, z: 6.3, since: '2026-09-06', symptoms: ['发热', '咳嗽', '咽痛'], level: 'watch',
    summary: '开学后安徽多地出现乙流相关讨论，以家长和学校通知为主。', evidence: ['此时有个乙流刚好的病人 在怀念上个周末', '一年级入学第二天，我不求孩子优秀，只求她平安自在'] },
  { id: 'l4', where: '巴西', pathogen: '基孔肯雅热', ratio: 1.59, z: 2.2, since: '2026-09-04', symptoms: ['febre', 'dor muscular'], level: 'watch',
    summary: '巴西多个城市开展灭蚊作业，基孔肯雅热与登革热通报同步增加。', evidence: ['Fumacê percorre três bairros nesta semana para combater o Aedes aegypti', 'Maracaju registra notificações de chikungunya'] },
]

export const SYMPTOMS = sym as { symptoms: string[]; provinces: { code: string; name: string; n: number }[]; cells: [string, string, number][] }
