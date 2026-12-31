import type { EChartsOption } from 'echarts'

/** Preserve visible endpoints and the observation cutoff, with sparse interior ticks. */
export function dateAxis(dates: string[], start?: string, end?: string, historyEnd?: string): EChartsOption['xAxis'] {
  const first = Math.max(0, start ? dates.indexOf(start) : 0)
  const last = Math.max(first, end ? dates.indexOf(end) : dates.length - 1)
  const segments = Math.min(5, Math.max(0, last - first))
  const ticks = new Set<number>([first, last])
  const cutoff = historyEnd ? dates.indexOf(historyEnd) : -1
  const hasCutoff = cutoff > first && cutoff < last
  if (hasCutoff) ticks.add(cutoff)
  const spacing = Math.max(1, Math.ceil((last - first) * .14))
  for (let i = 1; i < segments && ticks.size < 6; i++) {
    const index = first + Math.round((last - first) * i / segments)
    if ([...ticks].every(tick => Math.abs(tick - index) >= spacing)) ticks.add(index)
  }
  const staggerCutoff = hasCutoff && last - cutoff < spacing
  return {
    type: 'category', data: dates, boundaryGap: false,
    axisLabel: {
      interval: (index: number) => ticks.has(index),
      formatter: (value: string) => staggerCutoff && value === historyEnd ? `\n${value}` : value,
      showMinLabel: true, showMaxLabel: true, hideOverlap: false,
      align: 'right', alignMinLabel: 'left', alignMaxLabel: 'right', fontSize: 11, margin: 12, lineHeight: 15,
    },
    axisTick: { show: false },
  }
}
