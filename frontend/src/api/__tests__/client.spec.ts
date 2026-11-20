import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError, apiGet } from '../client'
import { useAppStore } from '../../stores/app'

const ok = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
const META = { source: 'mock', as_of: '2026-09-11', note: null }

describe('apiGet', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    localStorage.clear()
  })

  it('drops empty params and parses envelope', async () => {
    const fetchMock = vi.fn().mockResolvedValue(ok({ data: [1], meta: META }))
    vi.stubGlobal('fetch', fetchMock)
    const r = await apiGet<number[]>('/api/x', { a: '', b: undefined, c: 1 })
    expect(fetchMock.mock.calls[0][0]).toBe('/api/x?c=1')
    expect(r.meta.source).toBe('mock')
    expect(r.data).toEqual([1])
  })

  it('sends demo header when demo mode on', async () => {
    const fetchMock = vi.fn().mockResolvedValue(ok({ data: null, meta: META }))
    vi.stubGlobal('fetch', fetchMock)
    useAppStore().demoMode = true
    await apiGet('/api/x')
    expect(fetchMock.mock.calls[0][1].headers['X-Demo-Mode']).toBe('1')
  })

  it('throws ApiError with backend detail', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(ok({ detail: '开始日期晚于结束日期' }, 422)))
    await expect(apiGet('/api/x')).rejects.toMatchObject({ status: 422, message: '开始日期晚于结束日期' })
    await expect(apiGet('/api/x')).rejects.toBeInstanceOf(ApiError)
  })
})
