const MINUS = '−'

export function formatVolume(n: number): string {
  const a = Math.abs(n)
  if (a < 1e4) return Math.round(n).toLocaleString('en-US')
  if (a < 1e8) return `${(n / 1e4).toFixed(1)}万`
  return `${(n / 1e8).toFixed(2)}亿`
}

export function formatPct(x: number): string {
  const s = `${(Math.abs(x) * 100).toFixed(1)}%`
  return x < 0 ? `${MINUS}${s}` : `+${s}`
}
