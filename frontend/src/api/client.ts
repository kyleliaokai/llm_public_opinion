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
    throw new ApiError(res.status, detailOf(body, res.status))
  }
  if (body?.meta?.snapshot) useAppStore().snapshot = body.meta.snapshot
  return body as Envelope<T>
}

/** 不带演示模式头的请求，供智能体接口使用；非 2xx 抛 ApiError(status, detail)。 */
export async function apiRequest<T>(path: string, init?: RequestInit): Promise<Envelope<T>> {
  const res = await fetch(path, { ...init, headers: { Accept: 'application/json', ...init?.headers } })
  let body: any = null
  try { body = await res.json() } catch { /* non-JSON error page */ }
  if (!res.ok) throw new ApiError(res.status, detailOf(body, res.status))
  return body as Envelope<T>
}

export function detailOf(body: any, status: number): string {
  return typeof body?.detail === 'string' ? body.detail : `请求失败（${status}）`
}

export function apiPost<T>(path: string, body: unknown): Promise<Envelope<T>> {
  return apiRequest<T>(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
}
