import type { WarningRecord } from '@/api/types'
import { inWarningWindow, type WarningWindow } from './warningAccuracy'

const DAY = 86400000
const WEEK = 7 * DAY

interface TrendPoint {
  date: string
  label: string
  actual: number | null
  historical: number | null
  forecast: number | null
  threshold: number | null
}

function dateValue(value: string | null): number | null {
  const day = value?.slice(0, 10) ?? ''
  if (!/^\d{4}-\d{2}-\d{2}$/.test(day)) return null
  const time = Date.parse(`${day}T00:00:00Z`)
  return Number.isFinite(time) && new Date(time).toISOString().slice(0, 10) === day ? time : null
}

function weekLabel(time: number): string {
  const thursday = new Date(time + 3 * DAY)
  const year = thursday.getUTCFullYear()
  const week = Math.ceil(((thursday.getTime() - Date.UTC(year, 0, 1)) / DAY + 1) / 7)
  return `${year}-W${String(week).padStart(2, '0')}`
}

function merge(values: Map<number, number | null>, time: number, value: number | null) {
  const valid = value !== null && Number.isFinite(value) ? value : null
  values.set(time, values.has(time) && values.get(time) !== valid ? null : valid)
}

function forecastWeek(row: WarningRecord, start: number): boolean {
  const origin = dateValue(row.forecast_origin_date)
  if (origin === null || row.horizon === null || !Number.isInteger(row.horizon)
    || row.horizon < 1 || row.horizon > 4) return false
  const monday = origin - ((new Date(origin).getUTCDay() + 6) % 7) * DAY
  return start - monday === row.horizon * WEEK
}

export function warningTrend(rows: WarningRecord[], latest: WarningRecord[], window: WarningWindow,
  horizon: number, forecastType: string | null) {
  const actual = new Map<number, number | null>()
  const historical = new Map<number, number | null>()
  const forecast = new Map<number, number | null>()
  const thresholds = new Map<number, number | null>()
  const latestThresholds = new Map<number, number | null>()
  const dates = new Set<number>()
  const latestOrigin = dateValue(latest[0]?.forecast_origin_date ?? null)
  for (const row of rows) {
    const start = dateValue(row.start_date)
    const end = dateValue(row.end_date)
    if (start === null || end === null || end - start !== 6 * DAY || new Date(start).getUTCDay() !== 1
      || !inWarningWindow(row.start_date, window) || !inWarningWindow(row.end_date, window)) continue
    if (row.record_type === 'history') {
      dates.add(start)
      merge(actual, start, row.actual_rate)
      merge(thresholds, start, row.threshold_rate)
    } else if (row.record_type === 'forecast' && row.forecast_type === forecastType && row.horizon === horizon
      && dateValue(row.forecast_origin_date) !== latestOrigin && inWarningWindow(row.forecast_origin_date, window)
      && forecastWeek(row, start)) {
      dates.add(start)
      merge(historical, start, row.predicted_rate)
    }
  }
  for (const row of latest) {
    const start = dateValue(row.start_date)
    const end = dateValue(row.end_date)
    if (row.record_type !== 'forecast' || row.forecast_type !== forecastType || start === null || end === null
      || end - start !== 6 * DAY || new Date(start).getUTCDay() !== 1 || !forecastWeek(row, start)
      || !inWarningWindow(row.forecast_origin_date, window)) continue
    dates.add(start)
    merge(forecast, start, row.predicted_rate)
    merge(latestThresholds, start, row.threshold_rate)
  }
  const ordered = [...dates].sort((left, right) => left - right)
  const points: TrendPoint[] = []
  if (!ordered.length) return points
  for (let time = ordered[0]!; time <= ordered.at(-1)!; time += WEEK) {
    points.push({ date: new Date(time).toISOString().slice(0, 10), label: weekLabel(time),
      actual: actual.get(time) ?? null, historical: historical.get(time) ?? null,
      forecast: forecast.get(time) ?? null,
      threshold: (latestThresholds.has(time) ? latestThresholds.get(time) : thresholds.get(time)) ?? null })
  }
  return points
}
