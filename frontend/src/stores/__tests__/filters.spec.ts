import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it } from 'vitest'
import { useFiltersStore } from '../filters'

describe('filters store', () => {
  beforeEach(() => setActivePinia(createPinia()))

  it('round-trips query', () => {
    const f = useFiltersStore()
    f.applyQuery({ pathogens: 'influenza,rsv', country: 'CHN', province: '440000', range: '90d' }, '2026-09-11')
    expect(f.start).toBe('2026-06-14')
    expect(f.end).toBe('2026-09-11')
    expect(f.toQuery()).toEqual({ pathogens: 'influenza,rsv', country: 'CHN', province: '440000' })
  })

  it('defaults to last 90 days and empty query', () => {
    const f = useFiltersStore()
    f.applyQuery({}, '2026-09-11')
    expect([f.start, f.end]).toEqual(['2026-06-14', '2026-09-11'])
    expect(f.preset).toBe('90d')
    expect(f.toQuery()).toEqual({})
  })

  it('preserves an explicit 30-day range in shared links', () => {
    const f = useFiltersStore()
    f.applyQuery({ range: '30d' }, '2026-09-11')
    expect([f.start, f.end]).toEqual(['2026-08-13', '2026-09-11'])
    expect(f.toQuery()).toEqual({ range: '30d' })
  })

  it('clears province when country leaves CHN', () => {
    const f = useFiltersStore()
    f.applyQuery({ country: 'CHN', province: '440000' }, '2026-09-11')
    f.setCountry('USA')
    expect(f.province).toBeNull()
  })

  it('custom range is serialized', () => {
    const f = useFiltersStore()
    f.applyQuery({ start: '2025-07-01', end: '2025-08-31' }, '2026-09-11')
    expect(f.preset).toBe('custom')
    expect(f.toQuery()).toEqual({ start: '2025-07-01', end: '2025-08-31' })
  })

  it('all preset starts at coverage start', () => {
    const f = useFiltersStore()
    f.applyQuery({}, '2026-09-11')
    f.setPreset('all', '2026-09-11')
    expect([f.start, f.end]).toEqual(['2025-01-01', '2026-09-11'])
    expect(f.toQuery()).toEqual({ range: 'all' })
  })

  it('params drops province outside China and joins pathogens', () => {
    const f = useFiltersStore()
    f.applyQuery({ pathogens: 'covid19', country: 'USA', province: '440000' }, '2026-09-11')
    expect(f.params()).toEqual({ pathogens: 'covid19', country: 'USA', province: undefined, start: '2026-06-14', end: '2026-09-11' })
  })

  it('drops codes the dictionary no longer knows and reports them', () => {
    const f = useFiltersStore()
    f.applyQuery({ pathogens: 'influenza,gone', country: 'CHN', province: '999999' }, '2026-09-11')
    const removed = f.sanitize({ pathogens: new Set(['influenza']), countries: new Set(['CHN']), provinces: new Set(['440000']) })
    expect(removed).toEqual(['gone', '999999'])
    expect(f.pathogens).toEqual(['influenza'])
    expect(f.province).toBeNull()
    expect(f.toQuery()).toEqual({ pathogens: 'influenza', country: 'CHN' })
  })

  it('unknown country falls back to global', () => {
    const f = useFiltersStore()
    f.applyQuery({ country: 'XXX' }, '2026-09-11')
    expect(f.sanitize({ pathogens: new Set(), countries: new Set(['CHN']), provinces: new Set() })).toEqual(['XXX'])
    expect(f.country).toBeNull()
  })
})
