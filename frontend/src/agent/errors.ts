import { ApiError } from '@/api/client'

/** 给用户看的错误文字：后端的 detail 已是中文；浏览器自带的英文报错（Failed to fetch、SyntaxError 等）统一换成中文。 */
export function errorText(e: unknown): string {
  return e instanceof ApiError ? e.message : '网络连接失败，请稍后重试'
}
