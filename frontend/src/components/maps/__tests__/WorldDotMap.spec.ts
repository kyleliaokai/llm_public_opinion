import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, expect, it, vi } from 'vitest'
import { useMetaStore } from '@/stores/meta'
import WorldDotMap from '../WorldDotMap.vue'

afterEach(() => vi.unstubAllGlobals())

it('keeps the country name visible as the hovered country gains or loses volume data', async () => {
  setActivePinia(createPinia())
  useMetaStore().countries = [
    { iso3: 'BRA', name_zh: '巴西', name_en: 'Brazil', continent: '南美洲', lon: -52, lat: -10, volume: 0 },
  ]
  vi.stubGlobal('ResizeObserver', class { observe() {} disconnect() {} })
  vi.stubGlobal('fetch', async () => Response.json({
    bounds: { lonMin: -180, lonMax: 180, latMin: -56, latMax: 78 },
    step: 2, isos: ['BRA'], dots: [[-52, -10, 0]], centroids: { BRA: [-52, -10] },
  }))
  const map = mount(WorldDotMap, { props: { items: [], max: 0, selected: null } })
  await flushPromises()
  await map.get('[data-iso="BRA"]').trigger('mousemove')
  expect(map.get('.tip b').text()).toBe('巴西')
  expect(map.get('.tip .num').text()).toBe('暂无数据')

  const item = { iso3: 'BRA', name: '巴西', value: 0, surge: false }
  await map.setProps({ items: [item] })
  expect(map.get('.tip .num').text()).toBe('0 条')
  await map.setProps({ items: [{ ...item, value: 12 }], max: 12 })
  expect(map.get('.tip .num').text()).toBe('12 条')
  await map.setProps({ items: [] })
  expect(map.get('.tip b').text()).toBe('巴西')
  expect(map.get('.tip .num').text()).toBe('暂无数据')
  map.unmount()
})
