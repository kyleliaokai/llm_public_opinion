import { defineStore } from 'pinia'
import type { LocationQueryRaw } from 'vue-router'
import { COVERAGE_START, addDays, isIsoDate } from '@/utils/date'

export type Preset = '30d' | '90d' | '1y' | 'all' | 'custom'
const PRESET_DAYS: Record<'30d' | '90d' | '1y', number> = { '30d': 30, '90d': 90, '1y': 365 }

function str(v: unknown): string | null {
  const s = Array.isArray(v) ? v[0] : v
  return typeof s === 'string' && s.trim() ? s.trim() : null
}

export const useFiltersStore = defineStore('filters', {
  state: () => ({
    pathogens: [] as string[],
    country: null as string | null,
    province: null as string | null,
    start: '',
    end: '',
    preset: '90d' as Preset,
    coverageStart: COVERAGE_START,
    ready: false,
  }),
  actions: {
    setPreset(p: Exclude<Preset, 'custom'>, asOf: string) {
      this.preset = p
      this.end = asOf
      this.start = p === 'all' ? (this.coverageStart < asOf ? this.coverageStart : asOf) : addDays(asOf, -(PRESET_DAYS[p] - 1))
    },
    setCustom(start: string, end: string) {
      this.preset = 'custom'
      this.start = start
      this.end = end
    },
    setCountry(iso: string | null) {
      this.country = iso
      if (iso !== 'CHN') this.province = null
    },
    setProvince(code: string | null) {
      if (code) this.country = 'CHN'
      this.province = code
    },
    applyQuery(q: LocationQueryRaw, asOf: string) {
      const p = str(q.pathogens)
      this.pathogens = p ? Array.from(new Set(p.split(',').map((s) => s.trim()).filter(Boolean))) : []
      this.country = str(q.country)?.toUpperCase() ?? null
      this.province = this.country === 'CHN' ? str(q.province) : null
      const start = str(q.start)
      const end = str(q.end)
      const range = str(q.range)
      if (isIsoDate(start) && isIsoDate(end) && start <= end) this.setCustom(start, end)
      else if (range === '30d' || range === '90d' || range === '1y' || range === 'all') this.setPreset(range, asOf)
      else this.setPreset('90d', asOf)
      this.ready = true
    },
    /** Remove codes the dictionaries no longer know (old shared links). Returns what was removed. */
    sanitize(known: { pathogens: Set<string>; countries: Set<string>; provinces: Set<string> }): string[] {
      const removed: string[] = []
      const keep = this.pathogens.filter((c) => known.pathogens.has(c) || (removed.push(c), false))
      if (keep.length !== this.pathogens.length) this.pathogens = keep
      if (this.country && !known.countries.has(this.country)) {
        removed.push(this.country)
        this.setCountry(null)
      }
      if (this.province && !known.provinces.has(this.province)) {
        removed.push(this.province)
        this.province = null
      }
      return removed
    },
    toQuery(): Record<string, string> {
      const q: Record<string, string> = {}
      if (this.pathogens.length) q.pathogens = this.pathogens.join(',')
      if (this.country) q.country = this.country
      if (this.country === 'CHN' && this.province) q.province = this.province
      if (this.preset === 'custom') {
        q.start = this.start
        q.end = this.end
      } else if (this.preset !== '90d') q.range = this.preset
      return q
    },
    params(): Record<string, string | undefined> {
      return {
        pathogens: this.pathogens.join(',') || undefined,
        country: this.country ?? undefined,
        province: this.country === 'CHN' ? this.province ?? undefined : undefined,
        start: this.start,
        end: this.end,
      }
    },
  },
})
