import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { expect, it, vi } from 'vitest'
import { getOpinions } from '@/api/endpoints'
import { usePublications } from '@/composables/usePublications'
import { useFiltersStore } from '@/stores/filters'
import OpinionFeed from '../OpinionFeed.vue'

vi.mock('@/composables/usePublications', () => ({ usePublications: vi.fn() }))
vi.mock('@/api/endpoints', async importOriginal => ({
  ...await importOriginal<typeof import('@/api/endpoints')>(), getOpinions: vi.fn(),
}))

it('returns to the latest page on publication instead of reusing the previous snapshot cursor', async () => {
  setActivePinia(createPinia())
  useFiltersStore().applyQuery({}, '2026-12-07')
  let published = false
  const item = (headline: string) => ({ id: headline, headline, summary: null, source: '来源',
    pub_time: '2026-12-07 12:00:00', country_name: '中国', province_name: null, pathogens: [], url: null })
  const response = (items: unknown[], next_cursor: string | null) => ({
    data: { items, next_cursor, total: null, page: null, size: 20 },
    meta: { source: 'real', as_of: '2026-12-07', note: null },
  })
  vi.mocked(getOpinions).mockImplementation(async params => {
    if (published) return response([item('新副本新闻')], null) as any
    const cursor = params.cursor
    if (!cursor) return response([], 'a') as any
    if (cursor === 'a') return response([], 'b') as any
    if (cursor === 'b') return response([], 'c') as any
    return response([item('旧副本新闻')], null) as any
  })
  const wrapper = mount(OpinionFeed, { global: { stubs: {
    ChartCard: { template: '<section><slot name="actions"/><slot/></section>' },
  } } })
  try {
    await flushPromises()
    expect(getOpinions).toHaveBeenCalledTimes(3)
    await wrapper.find('button').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('旧副本新闻')
    expect(vi.mocked(getOpinions).mock.calls.at(-1)![0].cursor).toBe('c')
    const [options, refresh] = vi.mocked(usePublications).mock.calls.at(-1)!
    expect(options.datasets).toEqual(['domestic', 'overseas'])
    published = true
    refresh(false)
    await flushPromises()
    expect(vi.mocked(getOpinions).mock.calls.at(-1)![0].cursor).toBeNull()
    expect(wrapper.text()).toContain('新副本新闻')
  } finally { wrapper.unmount() }
})
