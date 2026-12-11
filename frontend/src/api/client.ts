import { useAppStore } from '@/stores/app'
import type { Envelope } from './types'

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message)
    this.name = 'ApiError'
  }
}

export type Params = Record<string, string | number | undefined | null>

export function buildUrl(path: string, params?: Params): string {
  const qs = new URLSearchParams()
  for (const [k, v] of Object.entries(params ?? {})) {
    if (v === undefined || v === null || v === '') continue
    qs.append(k, String(v))
  }
  const s = qs.toString()
  return s ? `${path}?${s}` : path
}

export async function apiGet<T>(path: string, params?: Params, signal?: AbortSignal): Promise<Envelope<T>> {
  const headers: Record<string, string> = { Accept: 'application/json' }
  if (useAppStore().demoMode) headers['X-Demo-Mode'] = '1'
  const res = await fetch(buildUrl(path, params), { headers, signal })
  let body: any = null
  try { body = await res.json() } catch { /* non-JSON error page */ }
  if (!res.ok) {
    const detail = typeof body?.detail === 'string' ? body.detail : `请求失败（${res.status}）`
    throw new ApiError(res.status, detail)
  }
  if (body?.meta?.snapshot) useAppStore().snapshot = body.meta.snapshot
  return body as Envelope<T>
}
