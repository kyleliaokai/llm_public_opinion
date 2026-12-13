import { describe, it, expect } from 'vitest'
import { renderAnswer, answerPlainText, formatSize } from '../markdown'

const DOC = { id: 'f2', filename: '流感声量分析报告.docx', type: 'document', mime_type: 'x', size: 544303, url: '/api/agent/files/c/m/f2' }

describe('markdown', () => {
  it('renders document links as file cards and images inline', () => {
    const html = renderAnswer('| a | b |\n|---|---|\n| 1 | 2 |\n\n![p.png](/api/agent/files/c/m/f1)\n\n[流感声量分析报告.docx](/api/agent/files/c/m/f2)', [DOC])
    expect(html).toContain('<table'); expect(html).toContain('<img'); expect(html).toContain('class="file-card"')
    expect(html).toContain('531.5 KB'); expect(html).toContain('download')
  })
  it('renders plain answer without file cards and escapes html', () => {
    const html = renderAnswer('没有可分析的数据。<script>x</script>', [])
    expect(html).not.toContain('file-card'); expect(html).not.toContain('<script>')
  })
  it('escapes file names in cards and image attributes', () => {
    const f = { ...DOC, filename: 'a<b>"c.docx' }
    const html = renderAnswer('[x](/api/agent/files/c/m/f2)\n\n![i"><b>](/api/agent/files/c/m/f1)', [f])
    expect(html).toContain('a&lt;b&gt;&quot;c.docx')
    expect(html).not.toContain('<b>')
  })
  it('external links open in new tab; image-type file urls are not cards', () => {
    const img = { ...DOC, type: 'image', url: '/api/agent/files/c/m/f1' }
    const html = renderAnswer('[o](https://example.com) [i](/api/agent/files/c/m/f1)', [img])
    expect(html).toContain('target="_blank"'); expect(html).not.toContain('file-card')
  })
  it('plain text drops image/file lines and their label lines', () => {
    expect(answerPlainText('正文\n\n声量趋势图：\n![p](/api/agent/files/c/m/f1)\n\nWord 分析报告：\n[r.docx](/api/agent/files/c/m/f2)')).toBe('正文')
  })
  it('keeps a label line not followed by a file line', () => {
    expect(answerPlainText('结论：\n正文')).toBe('结论：\n正文')
  })
  it('formatSize uses 1024', () => {
    expect([formatSize(512), formatSize(1024), formatSize(544303), formatSize(5 * 1024 * 1024)]).toEqual(['512 B', '1.0 KB', '531.5 KB', '5.0 MB'])
  })
})
