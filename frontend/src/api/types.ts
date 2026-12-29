export type Source = 'real' | 'mock' | 'mixed'
export interface SnapshotInfo { snapshot_id: string; snapshot_at: string; published_at: string; refresh_minutes: number; delayed: boolean }
export interface Meta { source: Source; as_of: string; note: string | null; snapshot?: SnapshotInfo }
export interface Envelope<T> { data: T; meta: Meta }

export type VolumeAlertLevel = 'normal' | 'alert' | 'insufficient'
export interface VolumeWeekComparison { warning_grade?: number | null; weekly_value?: number | null; previous_week_value?: number | null; weekly_change?: number | null; weekly_growth?: number | null; reason?: string; grade_reference_date?: string; warning_value?: number; warning_observed_days?: number }
export interface VolumeForecastPoint extends VolumeWeekComparison { date: string; horizon: number; value: number; lower: number | null; upper: number | null; level?: VolumeAlertLevel; origin_date?: string }
export interface VolumeBacktest { horizon: number; samples: number; mae: number | null; wape: number | null; error_radius: number | null }
export interface VolumeKeyword { keyword: string; category: 'pathogen' | 'symptom' }
export interface VolumeKeywordCoverageItem { keyword: string; recorded_days: number; first_record: string; last_record: string }
export interface VolumeKeywordCoverage { query_start: string | null; query_end: string | null; items: VolumeKeywordCoverageItem[] }
export interface VolumeWarningItem extends VolumeWeekComparison {
  country?: string; province?: string; country_name?: string
  keyword: string; category: 'pathogen' | 'symptom'; forecast_threshold: number | null; current: number | null; current_date: string | null; continuous_days: number
  stale: boolean; lag_days: number | null; baseline: number | null; watch_threshold: number | null; alert_threshold: number | null
  thresholds: number[]; intensity_thresholds: number[]; threshold_method: 'MEM'; training_seasons: number[]; season_start_week: number
  level: VolumeAlertLevel; reason: string; model: string | null
  history: (VolumeWeekComparison & { date: string; value: number | null; partial: boolean; baseline: number | null; alert_threshold: number | null; thresholds?: number[]; level?: VolumeAlertLevel })[]
  forecast: VolumeForecastPoint[]; forecast_history?: VolumeForecastPoint[]; backtest: VolumeBacktest[]
}
export interface VolumeWarningData {
  history_mode?: 'full' | 'observed' | 'none'
  history_today?: string
  reason?: string | null; stale?: boolean; coverage_start?: string | null; coverage_end?: string | null
  run_id: string; generated_at: string; data_as_of: string | null; country: string | null; province: string | null
  warning_window?: 'rolling_7_days'; threshold_unit?: 'count_per_7_days'
  granularity: 'day'; horizon: number; model_version: string; rule_version: string
  interval_label: string; alert_count: number; watch_count: number; items: VolumeWarningItem[]
  query_start?: string; query_end?: string; keyword_options?: string[]; keyword_dictionary: VolumeKeyword[]; dictionary_version?: string
}

export interface AsOfInfo { as_of: string; coverage_start?: string | null; last_sync_at: string | null; last_sync_status: string | null; daily_count_rows: number }
export interface PathogenOpt { code: string; name_zh: string; name_en: string | null; category: string; color: string | null; sort: number; volume: number }
export interface CountryOpt { iso3: string; name_zh: string; name_en: string | null; continent: string | null; lon: number | null; lat: number | null; volume: number }
export interface ProvinceOpt { code: string; name_zh: string; short_name: string; volume: number }
export interface Range { start: string; end: string }
export interface FilterDictionaries { pathogens: PathogenOpt[]; countries: CountryOpt[]; provinces: ProvinceOpt[]; keyword_dictionary: VolumeKeyword[] }

export interface OverviewWarning { warning_grade?: number; keyword: string; date: string; country: string | null; country_name: string; province: string | null; province_name: string | null }
export interface Kpi { key: 'volume' | 'countries' | 'pathogens' | 'alarms'; label: string; value: number | null; unit: string; change: number | null; change_kind: 'pct' | 'abs'; spark: number[]; source: Source; note: string | null; warnings?: OverviewWarning[] }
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
  coverage_start?: string | null; coverage_end?: string | null; reason?: string | null; stale?: boolean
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
  total: number | null
  unit: string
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
  news_monitoring_error?: string | null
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
export interface CountryVolume {
  start: string
  end: string
  dates: string[]
  total: number
  countries: { key: string; name: string; total: number; values: (number | null)[] }[]
}
export type IngestDataset = 'veracity' | 'domestic' | 'overseas' | 'daily_count' | 'volume_warning'
export interface IngestDayValue {
  value: number | null
  status: 'available' | 'zero' | 'no_records' | 'unknown'
}
export interface IngestDateSpan { start: string; end: string; days: number }
export interface IngestCoverage {
  start: string
  end: string
  checked_at: string
  coverage: {
    key: IngestDataset; name: string; first: string | null; latest: string | null
    recorded_days: number | null; ranges: IngestDateSpan[]; gaps: IngestDateSpan[]
    missing: IngestDateSpan[]; error: string | null
  }[]
  rows: ({ date: string } & Record<IngestDataset, IngestDayValue>)[]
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
