export type Source = 'real' | 'mock' | 'mixed'
export interface Meta { source: Source; as_of: string; note: string | null }
export interface Envelope<T> { data: T; meta: Meta }

export interface AsOfInfo { as_of: string; last_sync_at: string | null; last_sync_status: string | null; daily_count_rows: number }
export interface PathogenOpt { code: string; name_zh: string; name_en: string | null; category: string; color: string | null; sort: number; volume: number }
export interface CountryOpt { iso3: string; name_zh: string; name_en: string | null; continent: string | null; lon: number | null; lat: number | null; volume: number }
export interface ProvinceOpt { code: string; name_zh: string; short_name: string; volume: number }
export interface Range { start: string; end: string }
