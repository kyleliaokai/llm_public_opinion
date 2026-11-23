// 基于舆情周声量的预测与分级预警（原型用的简化模型，无外部依赖）。
// 关注线 = 历史周声量 P75，预警线 = P90；预测用对数阻尼趋势平滑，区间为 80%。

export type LevelName = '常态' | '关注' | '预警'
export const LEVEL_RANK: Record<LevelName, number> = { 常态: 0, 关注: 1, 预警: 2 }
export const MODEL_VERSION = 'vol-ets-v1'

export function quantile(xs: number[], q: number): number {
  if (!xs.length) return 0
  const s = [...xs].sort((a, b) => a - b)
  const pos = (s.length - 1) * q
  const lo = Math.floor(pos)
  const hi = Math.ceil(pos)
  return s[lo] + (s[hi] - s[lo]) * (pos - lo)
}

export function thresholds(series: number[]) {
  return { watch: Math.round(quantile(series, 0.75)), alert: Math.round(quantile(series, 0.9)) }
}

export function levelOf(v: number, th: { watch: number; alert: number }): LevelName {
  if (th.alert > 0 && v >= th.alert) return '预警'
  if (th.watch > 0 && v >= th.watch) return '关注'
  return '常态'
}

const ALPHA = 0.5
const BETA = 0.2
const PHI = 0.85

export function forecast(series: number[], h = 4) {
  if (series.length < 3) return { mean: Array(h).fill(series.at(-1) ?? 0), lo: Array(h).fill(0), hi: Array(h).fill(0) }
  const y = series.map((v) => Math.log1p(Math.max(v, 0)))
  let l = y[0]
  let b = 0
  const resid: number[] = []
  for (let t = 1; t < y.length; t++) {
    const pred = l + PHI * b
    resid.push(y[t] - pred)
    const nl = ALPHA * y[t] + (1 - ALPHA) * pred
    b = BETA * (nl - l) + (1 - BETA) * PHI * b
    l = nl
  }
  const mu = resid.reduce((s, e) => s + e, 0) / resid.length
  const sd = Math.sqrt(resid.reduce((s, e) => s + (e - mu) ** 2, 0) / Math.max(resid.length - 1, 1))
  const mean: number[] = []
  const lo: number[] = []
  const hi: number[] = []
  let acc = 0
  for (let k = 1; k <= h; k++) {
    acc += PHI ** k * b
    const f = l + acc
    const w = 1.28 * sd * Math.sqrt(k)
    mean.push(Math.max(0, Math.round(Math.expm1(f))))
    lo.push(Math.max(0, Math.round(Math.expm1(f - w))))
    hi.push(Math.max(0, Math.round(Math.expm1(f + w))))
  }
  return { mean, lo, hi }
}

/** 滚动回测：过去 origins 个起点，各提前 1..h 周的平均绝对百分比误差（0–1）。 */
export function backtest(series: number[], origins = 26, h = 4): number[] {
  const errs: number[][] = Array.from({ length: h }, () => [])
  const n = series.length
  for (let t = Math.max(8, n - origins - h); t <= n - h - 1; t++) {
    const f = forecast(series.slice(0, t + 1), h).mean
    for (let k = 0; k < h; k++) {
      const a = series[t + 1 + k]
      errs[k].push(Math.abs(f[k] - a) / Math.max(a, 1))
    }
  }
  return errs.map((e) => (e.length ? e.reduce((s, x) => s + x, 0) / e.length : NaN))
}

export interface SeriesStatus {
  current: number; previous: number; change: number | null
  th: { watch: number; alert: number }; level: LevelName
  history: LevelName[]; fc: ReturnType<typeof forecast>; fcLevels: LevelName[]; worst: LevelName
}

export function statusOf(series: number[]): SeriesStatus {
  const th = thresholds(series)
  const current = series.at(-1) ?? 0
  const previous = series.at(-2) ?? 0
  const fc = forecast(series)
  const fcLevels = fc.mean.map((v) => levelOf(v, th))
  const level = levelOf(current, th)
  const worst = [level, ...fcLevels].reduce((a, b) => (LEVEL_RANK[b] > LEVEL_RANK[a] ? b : a), '常态' as LevelName)
  return {
    current, previous, change: previous > 0 ? (current - previous) / previous : null, th, level,
    history: series.map((v) => levelOf(v, th)), fc, fcLevels, worst,
  }
}

/** YYYY-MM-DD（周一）→ ISO 周编号，如 2026-W36 */
export function isoWeek(monday: string): string {
  const [y, m, d] = monday.split('-').map(Number)
  const date = new Date(Date.UTC(y, m - 1, d))
  const day = date.getUTCDay() || 7
  date.setUTCDate(date.getUTCDate() + 4 - day)
  const yearStart = new Date(Date.UTC(date.getUTCFullYear(), 0, 1))
  const wk = Math.ceil(((date.getTime() - yearStart.getTime()) / 86400000 + 1) / 7)
  return `${date.getUTCFullYear()}-W${String(wk).padStart(2, '0')}`
}

export function addDaysIso(iso: string, n: number): string {
  const [y, m, d] = iso.split('-').map(Number)
  return new Date(Date.UTC(y, m - 1, d + n)).toISOString().slice(0, 10)
}

/** 数据截至日之前（含）的最后一个周日，保证只取完整周。 */
export function lastSunday(asOf: string): string {
  const [y, m, d] = asOf.split('-').map(Number)
  const dow = new Date(Date.UTC(y, m - 1, d)).getUTCDay()
  return addDaysIso(asOf, -dow)
}

export const HISTORY_START = '2025-01-06'
