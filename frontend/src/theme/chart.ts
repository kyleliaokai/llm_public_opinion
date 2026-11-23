// Chart palette — validated with the dataviz validator against #FFFFFF (see M1 plan, Global Constraints).
export const SERIES_COLORS = ['#2a78d6', '#eb6834', '#1baf7a', '#eda100', '#e87ba4', '#008300', '#6250d6']
export const OTHER_COLOR = '#9AA1AD'
export const SEQ_RAMP = ['#9EA8D2', '#8490C4', '#6B78B6', '#5262A6', '#2B3A8C', '#18225E']
export const NO_DATA = '#E6E8EC'
// 全球态势地图的声量分级色：由冷到暖 6 档，低档到高档依次加深（用户要求以不同颜色区分声量）
export const VOLUME_CLASS_COLORS = ['#5AA9E6', '#2BB3A3', '#8BC34A', '#F2B701', '#F57C1F', '#D62F3B']
export const STATUS = { normal: '#8A93A3', watch: '#fab219', alert: '#E5484D' } as const
export const INK = '#0E1726'
export const INK_2 = '#5B6475'

export const baseChartTheme = {
  color: SERIES_COLORS,
  backgroundColor: 'transparent',
  textStyle: { fontFamily: '-apple-system, "PingFang SC", system-ui, sans-serif', color: INK_2, fontSize: 11 },
  categoryAxis: {
    axisLine: { lineStyle: { color: '#E6E8EC' } },
    axisTick: { show: false },
    axisLabel: { color: INK_2 },
    splitLine: { show: false },
  },
  valueAxis: {
    axisLine: { show: false },
    axisTick: { show: false },
    axisLabel: { color: INK_2 },
    splitLine: { lineStyle: { color: '#F1F3F6' } },
  },
  legend: { textStyle: { color: INK }, itemWidth: 10, itemHeight: 10, icon: 'roundRect' },
  tooltip: {
    backgroundColor: '#FFFFFF',
    borderColor: '#E6E8EC',
    borderWidth: 1,
    textStyle: { color: INK, fontSize: 12 },
    extraCssText: 'box-shadow:0 4px 16px rgba(14,23,38,.08);border-radius:8px;',
  },
}
