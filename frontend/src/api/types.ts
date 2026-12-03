export type Source = 'real' | 'mock' | 'mixed'
export interface Meta { source: Source; as_of: string; note: string | null }
export interface Envelope<T> { data: T; meta: Meta }

export interface AsOfInfo { as_of: string; coverage_start?: string | null; last_sync_at: string | null; last_sync_status: string | null; daily_count_rows: number }
export interface PathogenOpt { code: string; name_zh: string; name_en: string | null; category: string; color: string | null; sort: number; volume: number }
export interface CountryOpt { iso3: string; name_zh: string; name_en: string | null; continent: string | null; lon: number | null; lat: number | null; volume: number }
export interface ProvinceOpt { code: string; name_zh: string; short_name: string; volume: number }
export interface Range { start: string; end: string }
export interface FilterDictionaries { pathogens: PathogenOpt[]; countries: CountryOpt[]; provinces: ProvinceOpt[] }

export interface Kpi { key: 'volume' | 'countries' | 'pathogens' | 'alarms'; label: string; value: number; unit: string; change: number | null; change_kind: 'pct' | 'abs'; spark: number[]; source: Source; note: string | null; forecast_origin?: string | null; warning_periods?: Range[] }
export interface WorldData { items: { iso3: string; name: string; value: number; surge: boolean }[]; max: number }
export interface ChinaData { items: { code: string; name: string; value: number; surge: boolean }[]; max: number }
export interface TrendSeries { pathogen: string; name: string; color: string | null; values: number[] }
export interface TrendData { granularity: 'day' | 'week'; dates: string[]; series: TrendSeries[] }
export interface Surge { country: string | null; country_name: string | null; province: string | null; province_name: string | null; pathogen: string; pathogen_name: string; ratio: number; z: number; recent: number; baseline: number }
export interface Opinion { id: string; scope: 'domestic' | 'overseas'; headline: string | null; summary: string | null; source: string | null; pub_type: string | null; pub_time: string; country: string | null; country_name: string | null; province: string | null; province_name: string | null; pathogens: string[]; url: string | null }
export interface OpinionPage { items: Opinion[]; total: number | null; page: number | null; size: number; next_cursor?: string | null }

export type VeracityLabel = 'true' | 'false' | 'uncertain' | 'unknown'
export interface VeracityCounts { total: number; true: number; false: number; uncertain: number; unknown: number }
export interface VeracitySummary {
  sum: VeracityCounts
  daily: (VeracityCounts & { date: string })[]
  platforms: (VeracityCounts & { name: string; rate: number })[]
  pathogens: (VeracityCounts & { name: string; rate: number })[]
  completed_days: number; expected_days: number; complete: boolean
}
export interface VeracitySample {
  id: string; scope: 'domestic' | 'overseas'; headline: string; source: string; pub_time: string; pub_date?: string
  place: string; pathogen: string; label: VeracityLabel; confidence: number | null
}
export interface VeracitySamplePage {
  items: VeracitySample[]; next_cursor: string | null; size: number; scan_limited: boolean
}

export interface WarningRecord {
  id: number
  region_code: string | null; region_name: string | null
  record_type: string | null; forecast_type: string | null
  year: number | null; week: number | null; start_date: string | null; end_date: string | null
  origin_year: number | null; origin_week: number | null; forecast_origin_date: string | null; horizon: number | null
  actual_rate: number | null; predicted_rate: number | null; threshold_rate: number | null
  level_code: number | null; level_name: string | null; is_alarm: number | null; risk_score: number | null
  model_version: string | null; rule_version: string | null
  source_dataset: string | null; rate_unit: string | null; archive_kind: string | null; history_kind: string | null
}
export interface SymptomData {
  symptoms: string[]
  provinces: { code: string; name: string; n: number }[]
  cells: { symptom: string; province: string; count: number | null; rate: number | null }[]
  completed_days: number; expected_days: number
  available_cells: number; missing_cells: number; invalid_cells: number
  reason: string | null
}
export interface IngestState {
  status: 'ok' | 'late' | 'todo'
  label: string
  updated_at?: string | null
  message?: string
  status_code?: string
}
export interface IngestTable extends IngestState {
  estimated?: boolean
  key: string
  name: string
  table: string
  rows: number | null
  latest: string | null
  days: number | null
  updated_at?: string | null
}
export interface IngestData {
  partitions?: Record<string, ResultPartitionStatus>
  direct?: boolean
  tables: IngestTable[]
  tasks: Record<'mysql' | 'veracity', IngestState>
  snapshot_at: string | null
  checked_at: string
  daily: { d: string; dom: number; ovs: number }[]
  sources: Record<'domestic' | 'overseas', { name: string; n: number }[]>
  provinces: { code: string; name: string; n: number }[]
  countries: { code: string; name: string; n: number }[]
  logs: {
    id: number; task: string; status: string; started_at: string; finished_at: string | null
    message: string; rows_domestic?: number; rows_overseas?: number; rows_daily_count?: number
    rows_warning?: number; rows?: number; days_written?: number; days_pending?: number; estimated?: boolean
  }[]
  config: {
    offline: boolean; sync_enabled: boolean; veracity_sync_enabled: boolean
    sync_interval_minutes: number; veracity_sync_interval_minutes: number; refresh_seconds: number
  }
}
export type ResultDataset = 'daily_count' | 'domestic' | 'overseas'
export type PublicationDataset = ResultDataset | 'veracity' | 'ingest'
export interface ResultPublications {
  identity: string
  datasets: Record<ResultDataset, { revision: number; published_at: string | null }>
    & Partial<Record<'veracity' | 'ingest', { revision: number; published_at: string | null }>>
}
export interface ResultPartitionStatus {
  revision: number
  published_at: string | null
  completed_days: number
  expected_days: number | null
  prepared_days: number | null
  complete: boolean
}
export interface IngestDictionaries {
  pending: { kind: string; alias_folded: string; alias_raw: string; scope: string | null; count: number }[]
  pending_total: number
  pending_occurrences: number
  pending_coverage?: { completed_days: number; expected_days: number | null; complete: boolean } | null
  pathogens: { code: string; name_zh: string; category: string; color: string | null; enabled: boolean }[]
  countries: { iso3: string; name_zh: string; name_en: string | null; continent: string | null }[]
  symptoms: { name: string; aliases: string[] }[]
  readonly: boolean
}
