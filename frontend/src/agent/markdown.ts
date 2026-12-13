import MarkdownIt from 'markdown-it'
import type { Token } from 'markdown-it'
import type { AgentFile } from '@/api/agent'

const md = new MarkdownIt({ html: false, linkify: false })
const esc = md.utils.escapeHtml

export function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`
}

type Env = { files?: AgentFile[] }
const fileOf = (env: Env, href: string | null) =>
  href ? env.files?.find((f) => f.type !== 'image' && f.url === href) : undefined

const defaultRender = (tokens: Token[], i: number, options: any, _env: unknown, self: any) =>
  self.renderToken(tokens, i, options)

const tableOpen = md.renderer.rules.table_open ?? defaultRender
md.renderer.rules.table_open = (tokens, i, options, env, self) => {
  tokens[i].attrJoin('class', 'tbl')
  return tableOpen(tokens, i, options, env, self)
}

const image = md.renderer.rules.image!
md.renderer.rules.image = (tokens, i, options, env, self) => {
  const src = esc(String(tokens[i].attrGet('src') ?? ''))
  return `<a href="${src}" target="_blank" rel="noopener">${image(tokens, i, options, env, self)}</a>`
}

const linkOpen = md.renderer.rules.link_open ?? defaultRender
md.renderer.rules.link_open = (tokens, i, options, env: any, self) => {
  const href = tokens[i].attrGet('href') as string | null
  const f = fileOf((env ?? {}) as Env, href)
  if (f) {
    // 丢弃原链接文字；默认的 link_close 输出 </a>
    let j = i + 1
    while (tokens[j].type !== 'link_close') { tokens[j].type = 'text'; tokens[j].content = ''; tokens[j].children = null; j++ }
    return `<a class="file-card" href="${esc(href!)}" download><span class="file-name">${esc(f.filename)}</span><span class="file-size">${formatSize(f.size)}</span>`
  }
  tokens[i].attrSet('target', '_blank')
  tokens[i].attrSet('rel', 'noopener')
  return linkOpen(tokens, i, options, env, self)
}

export function renderAnswer(src: string, files: AgentFile[]): string {
  return md.render(src, { files } satisfies Env)
}

const FILE_LINE = /^!?\[[^\]]*\]\(\/api\/agent\/files\/[^)]*\)$/

export function answerPlainText(src: string): string {
  const out: string[] = []
  for (const line of src.split('\n')) {
    if (FILE_LINE.test(line.trim())) {
      if (out.length && /[：:]\s*$/.test(out[out.length - 1])) out.pop()
      continue
    }
    out.push(line)
  }
  return out.join('\n').replace(/\n{3,}/g, '\n\n').trim()
}
