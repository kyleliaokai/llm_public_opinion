import type { EChartsOption } from 'echarts'
import type { CountryVolume } from '@/api/types'
import { formatVolume } from '@/utils/format'

const COLORS = ['#2B3A8C', '#2A78D6', '#1BAF7A', '#EDA100', '#6250D6', '#9AA1AD']
export const OTHER = '__other'
const escape = (value: string) => value.replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]!))
export function countrySlices(data: CountryVolume) {
  const sorted = [...data.countries].filter(c => c.key !== 'unknown' && c.total > 0).sort((a, b) => b.total - a.total || a.key.localeCompare(b.key))
  const slices = sorted.slice(0, 5).map((c, i) => ({ ...c, color: COLORS[i]! }))
  const rest = sorted.slice(5)
  if (rest.length) slices.push({ key: OTHER, name: '其他', total: rest.reduce((sum, c) => sum + c.total, 0), color: COLORS[5]!,
    values: data.dates.map((_, index) => {
      const values = rest.map(c => c.values[index]).filter((v): v is number => v != null)
      return values.length ? values.reduce((sum, v) => sum + v, 0) : null
    }) })
  return slices
}
export function countryPie(data: CountryVolume, selected: string | null): EChartsOption {
  const slices = countrySlices(data)
  return {
    animation: false,
    title: { text: formatVolume(slices.reduce((sum, c) => sum + c.total, 0)), subtext: '声量合计', left: 'center', top: '40%', itemGap: 6,
      textStyle: { color: '#0E1726', fontSize: 25, fontWeight: 400 }, subtextStyle: { color: '#8A93A3', fontSize: 12 } },
    tooltip: { trigger: 'item', confine: true, formatter: (p: any) => `${escape(p.name)}<br/>声量：${Number(p.value).toLocaleString('en-US')}<br/>占比：${Number(p.percent).toFixed(1)}%` },
    series: [{ type: 'pie', radius: ['49%', '70%'], center: ['50%', '48%'], selectedMode: 'single', selectedOffset: 5,
      avoidLabelOverlap: true, minAngle: 1,
      label: { show: true, color: '#5B6475', fontSize: 12, formatter: '{b}\n{d}%', lineHeight: 18 },
      labelLine: { length: 14, length2: 8, lineStyle: { color: '#B9C0CD' } },
      itemStyle: { borderWidth: 2, borderColor: '#fff', borderRadius: 3 },
      data: slices.map(s => ({ name: s.name, value: s.total, key: s.key, selected: selected === s.key,
        itemStyle: { color: s.color, opacity: selected && selected !== s.key ? 0.4 : 1 } })),
    }],
  }
}
export function countryTrend(data: CountryVolume, selected: string | null): EChartsOption {
  const slices = countrySlices(data)
  const countries = selected ? slices.filter(c => c.key === selected) : slices.filter(c => c.key !== OTHER).slice(0, 3)
  const zoom = data.dates.length > 62
  return {
    animation: false,
    grid: { left: 8, right: 18, top: 45, bottom: zoom ? 50 : 10, containLabel: true },
    legend: { top: 0, left: 0, type: 'scroll', icon: 'roundRect', itemHeight: 7, itemWidth: 15 },
    tooltip: { trigger: 'axis', confine: true, formatter: (params: any) => {
      const points = Array.isArray(params) ? params : [params]
      const index = points[0]?.dataIndex
      if (index == null) return ''
      return [escape(data.dates[index]!), ...countries.map(c => `${escape(c.name)}：${c.values[index] == null ? '无记录' : c.values[index]!.toLocaleString('en-US')}`)].join('<br/>')
    } },
    xAxis: { type: 'category', boundaryGap: false, data: data.dates, axisLabel: { formatter: (s: string) => s.slice(5), hideOverlap: true } },
    yAxis: { type: 'value', min: 0, minInterval: 1, axisLabel: { formatter: (n: number) => formatVolume(n) } },
    dataZoom: zoom ? [{ type: 'slider', bottom: 0, height: 20, showDetail: false }, { type: 'inside' }] : [],
    series: countries.map(c => ({ name: c.name, type: 'line', data: c.values, connectNulls: false,
      showSymbol: data.dates.length <= 31, symbolSize: 4, smooth: false,
      lineStyle: { width: 2, color: c.color }, itemStyle: { color: c.color }, emphasis: { focus: 'series' },
    })),
  }
}
