import type { PathogenOpt } from '@/api/types'
import { NO_DATA, OTHER_COLOR, SEQ_RAMP } from '@/theme/chart'

export interface FoldedSeries { key: string; name: string; color: string; values: number[] }

export function pathogenColor(code: string, pathogens: PathogenOpt[]): string | null {
  return pathogens.find((p) => p.code === code)?.color ?? null
}

export function foldSeries<T extends { pathogen: string; values: number[] }>(series: T[], pathogens: PathogenOpt[]): FoldedSeries[] {
  const byCode = new Map(pathogens.map((p) => [p.code, p]))
  const colored: { s: T; p: PathogenOpt }[] = []
  let other: number[] | null = null
  for (const s of series) {
    const p = byCode.get(s.pathogen)
    if (p?.color) colored.push({ s, p })
    else other = other ? other.map((v, i) => v + (s.values[i] ?? 0)) : [...s.values]
  }
  colored.sort((a, b) => a.p.sort - b.p.sort)
  const out: FoldedSeries[] = colored.map(({ s, p }) => ({ key: p.code, name: p.name_zh, color: p.color!, values: s.values }))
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
