export type Source = 'real' | 'mock' | 'mixed'
export interface Meta { source: Source; as_of: string; note: string | null }
export interface Envelope<T> { data: T; meta: Meta }

export interface AsOfInfo { as_of: string; last_sync_at: string | null; last_sync_status: string | null; daily_count_rows: number }
export interface PathogenOpt { code: string; name_zh: string; name_en: string | null; category: string; color: string | null; sort: number; volume: number }
export interface CountryOpt { iso3: string; name_zh: string; name_en: string | null; continent: string | null; lon: number | null; lat: number | null; volume: number }
export interface ProvinceOpt { code: string; name_zh: string; short_name: string; volume: number }
export interface Range { start: string; end: string }

export interface Kpi { key: 'volume' | 'countries' | 'pathogens' | 'alarms'; label: string; value: number; unit: string; change: number | null; change_kind: 'pct' | 'abs'; spark: number[]; source: Source; note: string | null }
export interface WorldData { items: { iso3: string; name: string; value: number; surge: boolean }[]; max: number }
export interface ChinaData { items: { code: string; name: string; value: number; surge: boolean }[]; max: number }
export interface TrendSeries { pathogen: string; name: string; color: string | null; values: number[] }
export interface TrendData { granularity: 'day' | 'week'; dates: string[]; series: TrendSeries[] }
export interface Surge { country: string | null; country_name: string | null; province: string | null; province_name: string | null; pathogen: string; pathogen_name: string; ratio: number; z: number; recent: number; baseline: number }
export interface Opinion { id: string; scope: 'domestic' | 'overseas'; headline: string | null; summary: string | null; source: string | null; pub_type: string | null; pub_time: string; country: string | null; country_name: string | null; province: string | null; province_name: string | null; pathogens: string[]; url: string | null }
export interface OpinionPage { items: Opinion[]; total: number; page: number; size: number }
