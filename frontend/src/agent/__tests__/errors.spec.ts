import { describe, expect, it } from 'vitest'
import { ApiError } from '@/api/client'
import { errorText } from '../errors'

describe('errorText', () => {
  it('ApiError 直接用后端的中文 detail', () => {
    expect(errorText(new ApiError(502, 'Dify：上游不可用'))).toBe('Dify：上游不可用')
  })

  it('浏览器的英文报错换成中文', () => {
    expect(errorText(new TypeError('Failed to fetch'))).toBe('网络连接失败，请稍后重试')
    expect(errorText(new SyntaxError('Unexpected token < in JSON'))).toBe('网络连接失败，请稍后重试')
    expect(errorText('boom')).toBe('网络连接失败，请稍后重试')
  })
})
