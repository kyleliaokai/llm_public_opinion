// 预警预测页数据：来自 public_opinion_flu_warning 的静态快照（457 行，is_current=1）。
import snap from './snapshot/warning.json'

export interface WarnRow {
  region_code: string; region_name: string; record_type: 'history' | 'forecast'; forecast_type: string
  year: number; week: number; start_date: string; end_date: string; origin_year: number; origin_week: number
  forecast_origin_date: string | null; horizon: number; actual_rate: number | null; predicted_rate: number | null
  threshold_rate: number; level_code: number; level_name: string; is_alarm: number; risk_score: number | null
  model_version: string; rule_version: string
}

export const WARN_META = snap.meta as Record<string, unknown>
export const ROWS = snap.rows as WarnRow[]

export const FORECAST_TYPES: Record<string, string> = { clinical: '仅临床', clinical_opinion: '临床 + 舆情' }
export const LEVEL_COLOR: Record<string, string> = { 常态: '#8A93A3', 关注: '#fab219', 预警: '#E5484D' }

export const wk = (y: number, w: number) => `${y}-W${String(w).padStart(2, '0')}`

export function dims() {
  const regions = [...new Map(ROWS.map((r) => [r.region_code, r.region_name])).entries()].map(([code, name]) => ({ code, name }))
  const types = [...new Set(ROWS.filter((r) => r.record_type === 'forecast').map((r) => r.forecast_type))]
  return { regions, types, indicators: [String(WARN_META.source_dataset ?? 'ILI')] }
}

export function history(region: string) {
  return ROWS.filter((r) => r.region_code === region && r.record_type === 'history').sort((a, b) => a.year - b.year || a.week - b.week)
}

export function latestOrigin(region: string, type: string): string | null {
  const o = ROWS.filter((r) => r.region_code === region && r.record_type === 'forecast' && r.forecast_type === type && r.forecast_origin_date)
    .map((r) => r.forecast_origin_date!)
  return o.sort().at(-1) ?? null
}

export function latestForecast(region: string, type: string) {
  const origin = latestOrigin(region, type)
  return ROWS.filter((r) => r.region_code === region && r.record_type === 'forecast' && r.forecast_type === type && r.forecast_origin_date === origin)
    .sort((a, b) => a.horizon - b.horizon)
}

/** 回测：预测行按 (year, week) 关联历史实际值，算各 horizon 的 MAE（百分点）。 */
export function backtest(region: string) {
  const actual = new Map(history(region).map((r) => [wk(r.year, r.week), r.actual_rate]))
  const out: Record<string, { horizon: number; mae: number; n: number }[]> = {}
  for (const type of dims().types) {
    out[type] = [1, 2, 3, 4].map((h) => {
      const errs = ROWS.filter((r) => r.region_code === region && r.record_type === 'forecast' && r.forecast_type === type && r.horizon === h)
        .map((r) => {
          const a = actual.get(wk(r.year, r.week))
          return a == null || r.predicted_rate == null ? null : Math.abs(r.predicted_rate - a)
        })
        .filter((e): e is number => e !== null)
      return { horizon: h, mae: errs.length ? (errs.reduce((s, e) => s + e, 0) / errs.length) * 100 : NaN, n: errs.length }
    })
  }
  return out
}
