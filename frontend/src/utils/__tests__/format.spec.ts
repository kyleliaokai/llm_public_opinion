import { describe, expect, it } from 'vitest'
import { formatPct, formatVolume } from '../format'

describe('format', () => {
  it('formats volume', () => {
    expect(formatVolume(9876)).toBe('9,876')
    expect(formatVolume(1284000)).toBe('128.4万')
    expect(formatVolume(321000000)).toBe('3.21亿')
  })
  it('formats pct with a true minus sign', () => {
    expect(formatPct(0.123)).toBe('+12.3%')
    expect(formatPct(-0.04)).toBe('−4.0%')
  })
})
