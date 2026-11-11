import { VueQueryPlugin, QueryClient } from '@tanstack/vue-query'
import { flushPromises, mount } from '@vue/test-utils'
import { createMemoryHistory, createRouter, RouterView } from 'vue-router'
import { describe, expect, it, vi } from 'vitest'
import ExamDetailView from './ExamDetailView.vue'

const draftExam = {
  id: 'exam-1',
  title: 'Prova de Ciências',
  total_questions: 2,
  default_options_count: 4,
  status: 'DRAFT',
  created_at: '2026-11-11T12:00:00Z',
  updated_at: '2026-11-11T12:00:00Z',
  questions: [
    { id: 'question-1', exam_id: 'exam-1', question_number: 1, options_count: 4, answer_key: null, is_custom_options: false },
    { id: 'question-2', exam_id: 'exam-1', question_number: 2, options_count: 4, answer_key: null, is_custom_options: false },
  ],
}

describe('ExamDetailView', () => {
  it('saves a complete answer key before publishing and then renders it read-only', async () => {
    const savedExam = {
      ...draftExam,
      questions: [
        { ...draftExam.questions[0], answer_key: 'B' },
        { ...draftExam.questions[1], answer_key: 'A' },
      ],
    }
    const publishedExam = { ...savedExam, status: 'PUBLISHED' }
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(jsonResponse(draftExam))
      .mockResolvedValueOnce(jsonResponse(savedExam))
      .mockResolvedValueOnce(jsonResponse(publishedExam))
    vi.stubGlobal('fetch', fetchMock)
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [{ path: '/provas/:id', component: ExamDetailView }, { path: '/upload', component: { template: '<div />' } }],
    })
    await router.push('/provas/exam-1')
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const wrapper = mount(RouterView, {
      global: { plugins: [router, [VueQueryPlugin, { queryClient }]] },
    })
    await flushPromises()

    await wrapper.get('input[name="answer-1"][value="B"]').setValue()
    await wrapper.get('input[name="answer-2"][value="A"]').setValue()
    expect(wrapper.text()).toContain('Alterações por salvar')
    await wrapper.get('button.save-answer-key').trigger('click')
    await flushPromises()
    expect(JSON.parse(fetchMock.mock.calls[1][1].body as string)).toEqual({
      questions: [
        { question_number: 1, options_count: 4, answer_key: 'B' },
        { question_number: 2, options_count: 4, answer_key: 'A' },
      ],
    })
    const publishButton = wrapper.get('button.publish-exam')
    expect(publishButton.attributes('disabled')).toBeUndefined()
    await publishButton.trigger('click')
    await flushPromises()

    expect(wrapper.text()).toContain('Publicada')
    expect(wrapper.findAll('input[type="radio"]')).toHaveLength(8)
    expect(wrapper.findAll('fieldset').every((fieldset) => fieldset.attributes('disabled') !== undefined)).toBe(true)
    expect(fetchMock.mock.calls[2][0]).toContain('/api/v1/exams/exam-1/publish')
    wrapper.unmount()
    queryClient.clear()
  })

  it('clears only an answer that falls outside a reduced option range', async () => {
    const answeredExam = {
      ...draftExam,
      questions: [
        { ...draftExam.questions[0], options_count: 26, answer_key: 'Z', is_custom_options: true },
        { ...draftExam.questions[1], answer_key: 'C' },
      ],
    }
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(jsonResponse(answeredExam)))
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [{ path: '/provas/:id', component: ExamDetailView }, { path: '/upload', component: { template: '<div />' } }],
    })
    await router.push('/provas/exam-1')
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const wrapper = mount(RouterView, {
      global: { plugins: [router, [VueQueryPlugin, { queryClient }]] },
    })
    await flushPromises()

    await wrapper.get('select[name="options-1"]').setValue('4')
    expect((wrapper.get('input[name="answer-1"][value="A"]').element as HTMLInputElement).checked).toBe(false)
    expect((wrapper.get('input[name="answer-2"][value="C"]').element as HTMLInputElement).checked).toBe(true)
    expect(wrapper.text()).toContain('A resposta da questão 1 foi removida')
    await wrapper.get('input[name="answer-1"][value="B"]').setValue()
    await wrapper.get('select[name="options-1"]').setValue('8')
    await wrapper.findAll('.answer-question')[0].get('button').trigger('click')
    expect((wrapper.get('select[name="options-1"]').element as HTMLSelectElement).value).toBe('4')
    expect((wrapper.get('input[name="answer-1"][value="B"]').element as HTMLInputElement).checked).toBe(true)
    await wrapper.findAll('.answer-question')[1].get('button.text-button:last-child').trigger('click')
    expect(wrapper.text()).toContain('1 questão pendente')
    wrapper.unmount()
    queryClient.clear()
  })

  it('keeps local answers after a save error and allows an explicit retry', async () => {
    const savedExam = {
      ...draftExam,
      questions: [
        { ...draftExam.questions[0], answer_key: 'B' },
        ...draftExam.questions.slice(1),
      ],
    }
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(jsonResponse(draftExam))
      .mockResolvedValueOnce(jsonResponse({
        code: 'DEPENDENCY_UNAVAILABLE',
        message: 'Serviço temporariamente indisponível.',
        details: [],
        request_id: 'test-request',
      }, 503))
      .mockResolvedValueOnce(jsonResponse(savedExam))
    vi.stubGlobal('fetch', fetchMock)
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [{ path: '/provas/:id', component: ExamDetailView }, { path: '/upload', component: { template: '<div />' } }],
    })
    await router.push('/provas/exam-1')
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const wrapper = mount(RouterView, {
      global: { plugins: [router, [VueQueryPlugin, { queryClient }]] },
    })
    await flushPromises()
    await wrapper.get('input[name="answer-1"][value="B"]').setValue()
    await wrapper.get('button.save-answer-key').trigger('click')
    await flushPromises()

    expect(wrapper.get('[role="alert"]').text()).toContain('Serviço temporariamente indisponível.')
    expect((wrapper.get('input[name="answer-1"][value="B"]').element as HTMLInputElement).checked).toBe(true)
    await wrapper.get('button.save-answer-key').trigger('click')
    await flushPromises()

    expect(fetchMock).toHaveBeenCalledTimes(3)
    expect(wrapper.get('[role="status"]').text()).toBe('Gabarito salvo.')
    wrapper.unmount()
    queryClient.clear()
  })

  it('blocks repeated answer key saves while the first request is pending', async () => {
    let resolveSave: ((response: Response) => void) | undefined
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(jsonResponse(draftExam))
      .mockImplementationOnce(() => new Promise<Response>((resolve) => { resolveSave = resolve }))
    vi.stubGlobal('fetch', fetchMock)
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [{ path: '/provas/:id', component: ExamDetailView }, { path: '/upload', component: { template: '<div />' } }],
    })
    await router.push('/provas/exam-1')
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const wrapper = mount(RouterView, {
      global: { plugins: [router, [VueQueryPlugin, { queryClient }]] },
    })
    await flushPromises()
    await wrapper.get('input[name="answer-1"][value="B"]').setValue()
    await wrapper.get('button.save-answer-key').trigger('click')
    await flushPromises()
    await wrapper.get('button.save-answer-key').trigger('click')

    expect(fetchMock).toHaveBeenCalledTimes(2)
    expect(wrapper.get('button.save-answer-key').attributes('disabled')).toBeDefined()
    resolveSave?.(jsonResponse({
      ...draftExam,
      questions: [
        { ...draftExam.questions[0], answer_key: 'B' },
        ...draftExam.questions.slice(1),
      ],
    }))
    await flushPromises()
    wrapper.unmount()
    queryClient.clear()
  })

  it('does not let a pending save replace a different exam opened meanwhile', async () => {
    const secondExam = {
      ...draftExam,
      id: 'exam-2',
      title: 'Prova de Matemática',
      questions: draftExam.questions.map((question) => ({ ...question, exam_id: 'exam-2' })),
    }
    let resolveSave: ((response: Response) => void) | undefined
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(jsonResponse(draftExam))
      .mockImplementationOnce(() => new Promise<Response>((resolve) => { resolveSave = resolve }))
      .mockResolvedValueOnce(jsonResponse(secondExam))
    vi.stubGlobal('fetch', fetchMock)
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [{ path: '/provas/:id', component: ExamDetailView }, { path: '/upload', component: { template: '<div />' } }],
    })
    await router.push('/provas/exam-1')
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const wrapper = mount(RouterView, {
      global: { plugins: [router, [VueQueryPlugin, { queryClient }]] },
    })
    await flushPromises()
    await wrapper.get('input[name="answer-1"][value="B"]').setValue()
    await wrapper.get('button.save-answer-key').trigger('click')
    await flushPromises()
    await router.push('/provas/exam-2')
    await flushPromises()

    expect(router.currentRoute.value.params.id).toBe('exam-2')
    expect(fetchMock.mock.calls.map(([url]) => url)).toContainEqual(expect.stringContaining('/exams/exam-2'))
    expect(fetchMock.mock.calls[1][0]).toContain('/exams/exam-1/answer-key')
    await vi.waitFor(() => expect(wrapper.get('h1').text()).toBe('Prova de Matemática'))
    resolveSave?.(jsonResponse({
      ...draftExam,
      questions: [
        { ...draftExam.questions[0], answer_key: 'B' },
        ...draftExam.questions.slice(1),
      ],
    }))
    await flushPromises()

    await vi.waitFor(() => expect(wrapper.get('h1').text()).toBe('Prova de Matemática'))
    expect(wrapper.text()).toContain('2 questões pendentes')
    wrapper.unmount()
    queryClient.clear()
  })
})

function jsonResponse(value: unknown, status = 200): Response {
  return new Response(JSON.stringify(value), { status, headers: { 'content-type': 'application/json' } })
}
