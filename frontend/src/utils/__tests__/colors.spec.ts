import { describe, expect, it } from 'vitest'
import type { PathogenOpt } from '@/api/types'
import { foldSeries, pathogenColor, seqColor } from '../colors'

const P = (code: string, sort: number, color: string | null): PathogenOpt =>
  ({ code, name_zh: code, name_en: code, category: 'respiratory', color, sort, volume: 0 })
const PATHOGENS = [P('influenza', 1, '#2a78d6'), P('covid19', 2, '#eb6834'), P('mycoplasma', 8, null), P('hiv', 20, null)]

describe('colors', () => {
  it('keeps explicitly selected pathogens visible without a preset color', () => {
    const out = foldSeries([{ pathogen: 'mycoplasma', values: [1] }], PATHOGENS, ['mycoplasma'])
    expect(out[0]).toMatchObject({ name: 'mycoplasma', values: [1] })
  })

  it('folds uncolored pathogens into 其他 preserving sort', () => {
    const out = foldSeries([{ pathogen: 'mycoplasma', values: [1, 2] }, { pathogen: 'covid19', values: [3, 4] }, { pathogen: 'hiv', values: [5, 6] }], PATHOGENS)
    expect(out.map((s) => s.key)).toEqual(['covid19', '__other'])
    expect(out[1].values).toEqual([6, 8])
    expect(out[1].name).toBe('其他')
  })

  it('omits 其他 when every series is colored and orders by sort', () => {
    const out = foldSeries([{ pathogen: 'covid19', values: [1] }, { pathogen: 'influenza', values: [2] }], PATHOGENS)
    expect(out.map((s) => s.key)).toEqual(['influenza', 'covid19'])
    expect(out[0].color).toBe('#2a78d6')
  })

  it('pathogenColor follows the dictionary, not the rank', () => {
    expect(pathogenColor('covid19', PATHOGENS)).toBe('#eb6834')
    expect(pathogenColor('hiv', PATHOGENS)).toBeNull()
    expect(pathogenColor('unknown', PATHOGENS)).toBeNull()
  })

  it('seqColor endpoints', () => {
    expect(seqColor(0)).toBe('#9ea8d2')
    expect(seqColor(1)).toBe('#18225e')
    expect(seqColor(NaN)).toBe('#E6E8EC')
    expect(seqColor(-1)).toBe('#E6E8EC')
  })
})
