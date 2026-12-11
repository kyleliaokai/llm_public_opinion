import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import type { AgentMessage, Conversation, Trace } from '@/api/agent'
import { ApiError } from '@/api/client'
import AgentView from '../AgentView.vue'

const api = vi.hoisted(() => ({
  authStatus: vi.fn(), login: vi.fn(), logout: vi.fn(), parameters: vi.fn(),
  conversations: vi.fn(), messages: vi.fn(), stop: vi.fn(), feedback: vi.fn(),
}))
const streamChat = vi.hoisted(() => vi.fn())
const toast = vi.hoisted(() => ({ error: vi.fn(), success: vi.fn() }))

vi.mock('@/api/agent', () => ({ agentApi: api, streamChat }))
vi.mock('vue-router', () => ({ useRoute: () => ({ query: {} }), useRouter: () => ({ replace: vi.fn() }) }))
vi.mock('element-plus', () => ({ ElMessage: toast }))

const env = <T>(data: T) => ({ data, meta: { source: 'real', as_of: '2026-12-10', note: null } })
const conv = (id: string, name: string): Conversation => ({ id, name, updated_at: 1 })
const MSG: AgentMessage = { id: 'm1', query: '江苏的流感声量', answer: '回答正文', files: [], feedback: null, created_at: 1, trace: null }

async function mountView() {
  const w = mount(AgentView)
  await flushPromises()
  return w
}

const convItems = (w: Awaited<ReturnType<typeof mountView>>) => w.findAll('.convs li')

describe('AgentView 打开对话', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    Element.prototype.scrollTo = vi.fn() // jsdom 没有实现元素滚动
    api.authStatus.mockResolvedValue(env({ required: false, ok: true }))
    api.parameters.mockResolvedValue(env({ opening_statement: '', suggested_questions: [] }))
    api.conversations.mockResolvedValue(env({ items: [conv('c1', '江苏'), conv('c2', '广东')], has_more: false }))
  })

  it('加载失败时不保留选中，再点一次会重试', async () => {
    api.messages.mockRejectedValueOnce(new ApiError(502, 'Dify：超时')).mockResolvedValueOnce(env({ items: [MSG] }))
    const w = await mountView()
    await convItems(w)[0].trigger('click')
    await flushPromises()
    expect(convItems(w)[0].classes()).not.toContain('on')
    expect(toast.error).toHaveBeenCalledWith('打开对话失败：Dify：超时')

    await convItems(w)[0].trigger('click')
    await flushPromises()
    expect(api.messages).toHaveBeenCalledTimes(2)
    expect(convItems(w)[0].classes()).toContain('on')
    expect(w.text()).toContain('回答正文')
  })

  it('过期的失败不影响之后打开的对话', async () => {
    let rejectFirst: (e: unknown) => void = () => {}
    api.messages
      .mockImplementationOnce(() => new Promise((_, reject) => { rejectFirst = reject }))
      .mockResolvedValueOnce(env({ items: [MSG] }))
    const w = await mountView()
    await convItems(w)[0].trigger('click')
    await convItems(w)[1].trigger('click')
    await flushPromises()
    rejectFirst(new ApiError(502, 'Dify：超时'))
    await flushPromises()
    expect(convItems(w)[1].classes()).toContain('on')
    expect(toast.error).not.toHaveBeenCalled()
  })

  it('打开时凭证失效：重新输入访问码后没有对话处于选中，追问发到新对话', async () => {
    api.messages.mockRejectedValueOnce(new ApiError(401, '需要访问码'))
    api.login.mockResolvedValue(env({ ok: true }))
    streamChat.mockImplementation(async function* () {})
    const w = await mountView()
    await convItems(w)[0].trigger('click')
    await flushPromises()
    expect(w.find('form.gate').exists()).toBe(true)

    await w.find('form.gate input').setValue('暗号')
    await w.find('form.gate').trigger('submit')
    await flushPromises()
    expect(w.find('form.gate').exists()).toBe(false)
    expect(convItems(w).some((li) => li.classes().includes('on'))).toBe(false)

    await w.find('.composer textarea').setValue('新问题')
    await w.find('.composer .send').trigger('click')
    await flushPromises()
    expect(streamChat).toHaveBeenCalledWith('新问题', null, expect.any(AbortSignal))
  })

  it('历史里已停止、失败的运行按执行过程记录显示，失败的可在原对话重试', async () => {
    const trace = (mid: string, status: Trace['status']): Trace => ({
      message_id: mid, conversation_id: 'c1', workflow_run_id: 'w', query: 'q', status,
      elapsed_s: 1, total_tokens: 0, nodes: [], created_at: '',
    })
    api.messages.mockResolvedValueOnce(env({
      items: [
        { ...MSG, id: 'm1', query: '停下的问题', answer: '', trace: trace('m1', 'stopped') },
        { ...MSG, id: 'm2', query: '失败的问题', answer: '', trace: trace('m2', 'failed') },
      ],
    }))
    streamChat.mockImplementation(async function* () {})
    const w = await mountView()
    await convItems(w)[0].trigger('click')
    await flushPromises()
    expect(w.find('.stopped').text()).toBe('已停止生成')
    expect(w.find('.failed').text()).toContain('运行失败')

    await w.find('.failed button').trigger('click')
    await flushPromises()
    expect(streamChat).toHaveBeenCalledWith('失败的问题', 'c1', expect.any(AbortSignal))
  })

  it('输入框最多 2000 字，与后端限制一致', async () => {
    const w = await mountView()
    expect(w.find('.composer textarea').attributes('maxlength')).toBe('2000')
  })
})
