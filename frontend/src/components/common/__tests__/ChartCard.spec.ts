import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import ChartCard from '../ChartCard.vue'

describe('ChartCard', () => {
  it('shows the backend note under the header', () => {
    const w = mount(ChartCard, { props: { title: 't', source: 'mock', note: '已忽略未知病原：gone' } })
    expect(w.find('.card-note').text()).toBe('已忽略未知病原：gone')
  })
  it('renders no note row when there is none', () => {
    const w = mount(ChartCard, { props: { title: 't', note: null } })
    expect(w.find('.card-note').exists()).toBe(false)
  })
})
