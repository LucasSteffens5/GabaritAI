import { VueQueryPlugin, QueryClient } from '@tanstack/vue-query'
import { flushPromises, mount } from '@vue/test-utils'
import { createMemoryHistory, createRouter, RouterView } from 'vue-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import ReviewView from './ReviewView.vue'

const exam = {
  id: 'exam-1',
  title: 'Prova de Ciências',
  total_questions: 1,
  default_options_count: 4,
  status: 'PUBLISHED',
  created_at: '2026-11-11T12:00:00Z',
  updated_at: '2026-11-11T12:00:00Z',
  questions: [
    { id: 'question-1', exam_id: 'exam-1', question_number: 1, options_count: 2, answer_key: 'B', is_custom_options: true },
  ],
}

const pendingQueue = {
  pending_submission_count: 1,
  pending_question_count: 1,
  items: [{
    submission_id: 'submission-1',
    student_identifier: 'aluno-sintetico',
    image_url: '/api/v1/submissions/submission-1/image',
    questions: [{
      question_number: 1,
      valid_options: ['A', 'B'],
      read_option: 'A',
      confidence: 0.6,
      uncertainty_reason: 'Marcação muito fraca/rasura',
      ocr_model_version: 'PaddlePaddle/latin_PP-OCRv5_mobile_rec@ab2cd5c',
    }],
  }],
}

function jsonResponse(value: unknown, status = 200): Response {
  return new Response(JSON.stringify(value), {
    status,
    headers: { 'content-type': 'application/json' },
  })
}

async function mountReview(fetchMock: ReturnType<typeof vi.fn>) {
  vi.stubGlobal('fetch', fetchMock)
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/revisao', component: ReviewView }],
  })
  await router.push('/revisao?examId=exam-1')
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const wrapper = mount(RouterView, {
    global: { plugins: [router, [VueQueryPlugin, { queryClient }]] },
  })
  await flushPromises()
  return { wrapper, queryClient }
}

afterEach(() => vi.unstubAllGlobals())

describe('ReviewView', () => {
  it('shows missing detections as review work without inventing a blank answer', async () => {
    const emptyRead = {
      ...pendingQueue,
      items: [{
        ...pendingQueue.items[0],
        questions: [{
          ...pendingQueue.items[0].questions[0],
          read_option: null,
          confidence: null,
          uncertainty_reason: 'Nenhuma marca foi localizada. Confirme a resposta na foto.',
        }],
      }],
    }
    const fetchMock = vi.fn((input: string | URL | Request) => {
      const url = String(input)
      if (url.includes('/exams?')) return Promise.resolve(jsonResponse({ items: [exam], total: 1, limit: 100, offset: 0 }))
      if (url.endsWith('/exams/exam-1')) return Promise.resolve(jsonResponse(exam))
      if (url.endsWith('/review-queue')) return Promise.resolve(jsonResponse(emptyRead))
      throw new Error(`Unexpected request ${url}`)
    })
    const { wrapper, queryClient } = await mountReview(fetchMock)

    expect(wrapper.text()).toContain('Sem sugestão')
    expect(wrapper.text()).toContain('Indisponível')
    expect(wrapper.text()).toContain('Confirme a resposta na foto')
    expect(wrapper.text()).not.toContain('Indisponível%')
    wrapper.unmount()
    queryClient.clear()
  })

  it('saves a decision and advances to the completed queue', async () => {
    const queues = [pendingQueue, {
      pending_submission_count: 0,
      pending_question_count: 0,
      items: [],
    }]
    const fetchMock = vi.fn((input: string | URL | Request, init?: RequestInit) => {
      const url = String(input)
      if (url.includes('/exams?')) {
        return Promise.resolve(jsonResponse({ items: [exam], total: 1, limit: 100, offset: 0 }))
      }
      if (url.endsWith('/exams/exam-1')) return Promise.resolve(jsonResponse(exam))
      if (url.endsWith('/review-queue')) return Promise.resolve(jsonResponse(queues.shift() ?? queues[0]))
      if (url.endsWith('/resolve')) {
        return Promise.resolve(jsonResponse({ id: 'submission-1', answers: [] }))
      }
      throw new Error(`Unexpected request ${init?.method ?? 'GET'} ${url}`)
    })
    const { wrapper, queryClient } = await mountReview(fetchMock)

    expect(wrapper.text()).toContain('Marcação muito fraca/rasura')
    expect(wrapper.text()).toContain('PaddlePaddle/latin_PP-OCRv5_mobile_rec@ab2cd5c')
    await wrapper.get('.review-image-viewport img').trigger('load')
    await wrapper.get('button.decision-option').trigger('click')
    await flushPromises()

    const patchCall = fetchMock.mock.calls.find(([url, init]) =>
      String(url).endsWith('/resolve') && init?.method === 'PATCH')
    expect(patchCall).toBeDefined()
    expect(JSON.parse(String(patchCall?.[1]?.body))).toEqual({ decision: 'A' })
    expect(wrapper.text()).toContain('Revisão concluída')
    wrapper.unmount()
    queryClient.clear()
  })

  it('keeps the decision available and retries a recoverable save failure', async () => {
    const queues = [pendingQueue, {
      pending_submission_count: 0,
      pending_question_count: 0,
      items: [],
    }]
    let saveAttempts = 0
    const fetchMock = vi.fn((input: string | URL | Request, init?: RequestInit) => {
      const url = String(input)
      if (url.includes('/exams?')) {
        return Promise.resolve(jsonResponse({ items: [exam], total: 1, limit: 100, offset: 0 }))
      }
      if (url.endsWith('/exams/exam-1')) return Promise.resolve(jsonResponse(exam))
      if (url.endsWith('/review-queue')) {
        return Promise.resolve(jsonResponse(queues.shift() ?? queues.at(-1)))
      }
      if (url.endsWith('/resolve') && init?.method === 'PATCH') {
        saveAttempts += 1
        if (saveAttempts === 1) {
          return Promise.resolve(jsonResponse({
            code: 'DEPENDENCY_UNAVAILABLE',
            message: 'Serviço temporariamente indisponível.',
            details: [],
            request_id: 'request-1',
          }, 503))
        }
        return Promise.resolve(jsonResponse({ id: 'submission-1', answers: [] }))
      }
      throw new Error(`Unexpected request ${init?.method ?? 'GET'} ${url}`)
    })
    const { wrapper, queryClient } = await mountReview(fetchMock)

    await wrapper.get('.review-image-viewport img').trigger('load')
    await wrapper.get('button.decision-option').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('Serviço temporariamente indisponível.')

    await wrapper.get('[role="alert"] button').trigger('click')
    await flushPromises()

    expect(saveAttempts).toBe(2)
    expect(wrapper.text()).toContain('Revisão concluída')
    const decisions = fetchMock.mock.calls
      .filter(([url, init]) => String(url).endsWith('/resolve') && init?.method === 'PATCH')
      .map(([, init]) => JSON.parse(String(init?.body)))
    expect(decisions).toEqual([{ decision: 'A' }, { decision: 'A' }])
    wrapper.unmount()
    queryClient.clear()
  })

  it('refreshes the queue after a conflicting decision elsewhere', async () => {
    const queues = [pendingQueue, {
      pending_submission_count: 0,
      pending_question_count: 0,
      items: [],
    }]
    const fetchMock = vi.fn((input: string | URL | Request, init?: RequestInit) => {
      const url = String(input)
      if (url.includes('/exams?')) {
        return Promise.resolve(jsonResponse({ items: [exam], total: 1, limit: 100, offset: 0 }))
      }
      if (url.endsWith('/exams/exam-1')) return Promise.resolve(jsonResponse(exam))
      if (url.endsWith('/review-queue')) {
        return Promise.resolve(jsonResponse(queues.shift() ?? queues.at(-1)))
      }
      if (url.endsWith('/resolve') && init?.method === 'PATCH') {
        return Promise.resolve(jsonResponse({
          code: 'STATE_CONFLICT',
          message: 'A resposta já foi decidida.',
          details: [],
          request_id: 'request-2',
        }, 409))
      }
      throw new Error(`Unexpected request ${init?.method ?? 'GET'} ${url}`)
    })
    const { wrapper, queryClient } = await mountReview(fetchMock)

    await wrapper.get('.review-image-viewport img').trigger('load')
    await wrapper.get('button.decision-option').trigger('click')
    await flushPromises()

    expect(wrapper.text()).toContain('Esta resposta mudou. A fila foi atualizada.')
    expect(wrapper.text()).toContain('Revisão concluída')
    wrapper.unmount()
    queryClient.clear()
  })
})
