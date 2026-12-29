import type { PathogenOpt } from '@/api/types'
import { NO_DATA, OTHER_COLOR, SEQ_RAMP, SERIES_COLORS, VOLUME_CLASS_COLORS } from '@/theme/chart'

export interface FoldedSeries { key: string; name: string; color: string; values: number[] }

export function pathogenColor(code: string, pathogens: PathogenOpt[]): string | null {
  return pathogens.find((p) => p.code === code)?.color ?? null
}

export function foldSeries<T extends { pathogen: string; values: number[] }>(
  series: T[], pathogens: PathogenOpt[], selected: string[] = [],
): FoldedSeries[] {
  const byCode = new Map(pathogens.map((p) => [p.code, p]))
  const colored: { s: T; p: PathogenOpt }[] = []
  let other: number[] | null = null
  for (const s of series) {
    const p = byCode.get(s.pathogen)
    if (p && (p.color || selected.includes(p.code))) colored.push({ s, p })
    else other = other ? other.map((v, i) => v + (s.values[i] ?? 0)) : [...s.values]
  }
  colored.sort((a, b) => a.p.sort - b.p.sort)
  const used = new Set(colored.map(({ p }) => p.color))
  const available = SERIES_COLORS.filter(color => !used.has(color))
  const out: FoldedSeries[] = colored.map(({ s, p }, i) => ({
    key: p.code, name: p.name_zh, color: p.color ?? available.shift() ?? SERIES_COLORS[i % SERIES_COLORS.length]!, values: s.values,
  }))
  if (other) out.push({ key: '__other', name: '其他', color: OTHER_COLOR, values: other })
  return out
}

const hex = (h: string) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16))
const toHex = (c: number[]) => '#' + c.map((v) => Math.round(v).toString(16).padStart(2, '0')).join('')

export function seqColor(t: number): string {
  if (!Number.isFinite(t) || t < 0) return NO_DATA
  const x = Math.min(t, 1) * (SEQ_RAMP.length - 1)
  const i = Math.min(Math.floor(x), SEQ_RAMP.length - 2)
  const f = x - i
  const a = hex(SEQ_RAMP[i])
  const b = hex(SEQ_RAMP[i + 1])
  return toHex(a.map((v, k) => v + (b[k] - v) * f))
}


/* ---------- 声量分级设色 ---------- */
function round2(x: number): number {
  if (x <= 0) return 0
  const k = 10 ** (Math.floor(Math.log10(x)) - 1)
  return Math.round(x / k) * k
}

/** 按分位数（1/6 … 5/6）生成 5 个分界，取两位有效数字，得到最多 6 档，使各档国家数量大致均衡。 */
export function volumeBreaks(values: number[]): number[] {
  const v = values.filter((x) => x > 0).sort((a, b) => a - b)
  if (v.length < 2) return []
  const q = (p: number) => v[Math.min(v.length - 1, Math.floor(p * v.length))]
  const raw = [1, 2, 3, 4, 5].map((i) => round2(q(i / 6))).filter((x) => x >= 1)
  return [...new Set(raw)].sort((a, b) => a - b)
}

export function volumeClass(v: number, breaks: number[]): number {
  let i = 0
  while (i < breaks.length && v >= breaks[i]) i++
  return i
}

export function classColor(i: number, nClasses: number): string {
  if (nClasses <= 1) return VOLUME_CLASS_COLORS.at(-1)!
  return VOLUME_CLASS_COLORS[Math.round((i * (VOLUME_CLASS_COLORS.length - 1)) / (nClasses - 1))]
}

export function volumeColor(v: number, breaks: number[]): string {
  if (!(v > 0)) return NO_DATA
  return classColor(volumeClass(v, breaks), breaks.length + 1)
}

const trim = (x: number) => String(Number(x.toFixed(1)))
const short = (n: number) => (n < 1e3 ? `${n}` : n < 1e4 ? `${trim(n / 1e3)}千` : `${trim(n / 1e4)}万`)

export function volumeLegend(breaks: number[]): { label: string; color: string }[] {
  const n = breaks.length + 1
  return Array.from({ length: n }, (_, i) => ({
    color: classColor(i, n),
    label: i === 0 ? `<${short(breaks[0] ?? 0)}` : i === n - 1 ? `≥${short(breaks[i - 1])}` : `${short(breaks[i - 1])}–${short(breaks[i])}`,
  }))
}
