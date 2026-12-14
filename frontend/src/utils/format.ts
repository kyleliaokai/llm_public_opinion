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

const dateTimeFormatter = new Intl.DateTimeFormat('zh-CN', {
  timeZone: 'Asia/Shanghai',
  year: 'numeric', month: '2-digit', day: '2-digit',
  hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23',
})

export function formatDateTime(value: string | null | undefined): string {
  if (!value) return '—'
  const normalized = value.trim().replace(' ', 'T')
  const timestamp = /(?:Z|[+-]\d{2}:?\d{2})$/i.test(normalized) ? normalized : normalized + '+08:00'
  const date = new Date(timestamp)
  if (Number.isNaN(date.getTime())) return '—'
  const parts = Object.fromEntries(dateTimeFormatter.formatToParts(date).map((part) => [part.type, part.value]))
  return `${parts.year}-${parts.month}-${parts.day} ${parts.hour}:${parts.minute}:${parts.second}`
}
