import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import PathogenDonut from '../PathogenDonut.vue'
import { useFiltersStore } from '@/stores/filters'
import { useMetaStore } from '@/stores/meta'

vi.mock('@/composables/usePublications', () => ({ usePublications: vi.fn() }))
vi.mock('@/components/charts/EChart.vue', () => ({ default: { name: 'EChart', props: ['option', 'height'], template: '<div class="echart-stub"></div>' } }))

const META = { source: 'mock', as_of: '2026-09-11', note: null }
const P = (code: string, name_zh: string, sort: number, color: string | null) =>
  ({ code, name_zh, name_en: code, category: 'respiratory', color, sort, volume: 0 })

function mockTrend(series: { pathogen: string; values: number[] }[]) {
  vi.stubGlobal('fetch', vi.fn().mockImplementation(() => Promise.resolve(new Response(JSON.stringify({
    data: { granularity: 'day', dates: ['2026-09-10', '2026-09-11'], series: series.map((s) => ({ ...s, name: s.pathogen, color: null })) },
    meta: META,
  })))))
}

describe('PathogenDonut', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    setActivePinia(createPinia())
    useMetaStore().pathogens = [P('influenza', '流感', 1, '#2a78d6'), P('covid19', '新冠', 2, '#eb6834'), P('hiv', '艾滋病', 20, null)]
    useFiltersStore().applyQuery({}, '2026-09-11')
  })

  afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals() })

  it('shows legend rows with pct and value for every slice', async () => {
    mockTrend([{ pathogen: 'covid19', values: [30, 30] }, { pathogen: 'influenza', values: [20, 20] }, { pathogen: 'hiv', values: [10, 10] }])
    const w = mount(PathogenDonut)
    await vi.advanceTimersByTimeAsync(150)
    await flushPromises()
    const rows = w.findAll('.legend-row').map((r) => r.findAll('span').map((s) => s.text().trim()).join(' '))
    expect(rows).toEqual(['流感 33.3% 40', '新冠 50.0% 60', '其他 16.7% 20'])
    w.unmount()
  })

  it('single pathogen renders hero number instead of donut', async () => {
    mockTrend([{ pathogen: 'influenza', values: [20, 20] }])
    const w = mount(PathogenDonut)
    await vi.advanceTimersByTimeAsync(150)
    await flushPromises()
    expect(w.find('.hero-number').text()).toContain('40')
    expect(w.find('.echart-stub').exists()).toBe(false)
    w.unmount()
  })
})
