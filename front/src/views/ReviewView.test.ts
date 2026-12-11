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
    image_revision: 1,
    coverage_complete: true,
    missing_printed_numbers: [],
    question_regions: [],
    questions: [{
      question_number: 1,
      printed_number: 1,
      detected_printed_number: 1,
      question_located: true,
      question_region: null,
      question_region_id: null,
      valid_options: ['A', 'B'],
      read_option: 'A',
      confidence: 0.6,
      uncertainty_reason: 'Marcação muito fraca/rasura',
      ocr_model_version: 'PaddlePaddle/latin_PP-OCRv5_mobile_rec@ab2cd5c',
      suggestion_source: 'yolo_boxes',
      ocr_was_run: true,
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
          uncertainty_reason: 'Não localizamos uma marca com segurança. Confira a imagem.',
          suggestion_source: 'image_analysis',
          ocr_was_run: true,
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
    expect(wrapper.text()).toContain('Detecção automática falhou')
    expect(wrapper.text()).toContain('Não calculada')
    expect(wrapper.text()).toContain('Análise da imagem')
    expect(wrapper.text()).toContain('OCR executado')
    expect(wrapper.text()).toContain('PaddleOCR v5 (CPU)')
    expect(wrapper.text()).not.toContain('PaddlePaddle/latin_PP-OCRv5_mobile_rec@')
    expect(wrapper.text()).toContain('Não localizamos uma marca com segurança')
    expect(wrapper.text()).not.toContain('Indisponível%')
    wrapper.unmount()
    queryClient.clear()
  })

  it.each([
    'Não localizamos todas as alternativas. Confira se a questão inteira aparece na foto.',
    'Há muitas linhas compatíveis com as alternativas. Revise o enquadramento da questão na foto.',
    'A imagem permite mais de uma sequência de alternativas. Revise a questão na foto.',
    'Não conseguimos ler a sequência de alternativas. Revise os rótulos na foto.',
    'Não identificamos uma marca única. Confirme se está em branco ou escolha a letra.',
    'Há marcas em mais de uma alternativa. Confira a imagem e escolha a resposta.',
    'A marca e o rótulo ilegível não coincidem. Revise a associação na foto.',
    'Não localizamos uma marca com segurança. Confirme se está em branco ou escolha a letra.',
    'O YOLO detectou mais de uma marca. Confira a imagem e escolha a resposta.',
    'A marca não pôde ser associada a uma alternativa. Confira a questão na foto.',
    'O recorte da letra ficou vazio. Confira o enquadramento da questão.',
    'O OCR não conseguiu ler o rótulo da alternativa. Revise a letra na foto.',
    'O OCR não reconheceu um rótulo válido. Revise a letra na foto.',
    'A leitura da letra ficou pouco nítida. Revise a alternativa na foto.',
  ])('shows a clear Portuguese explanation for detection failure: %s', async (reason) => {
    const failedQueue = {
      ...pendingQueue,
      items: [{
        ...pendingQueue.items[0],
        questions: [{
          ...pendingQueue.items[0].questions[0],
          read_option: null,
          confidence: null,
          uncertainty_reason: reason,
          suggestion_source: 'image_analysis',
          ocr_was_run: true,
        }],
      }],
    }
    const fetchMock = vi.fn((input: string | URL | Request) => {
      const url = String(input)
      if (url.includes('/exams?')) return Promise.resolve(jsonResponse({ items: [exam], total: 1, limit: 100, offset: 0 }))
      if (url.endsWith('/exams/exam-1')) return Promise.resolve(jsonResponse(exam))
      if (url.endsWith('/review-queue')) return Promise.resolve(jsonResponse(failedQueue))
      throw new Error(`Unexpected request ${url}`)
    })
    const { wrapper, queryClient } = await mountReview(fetchMock)

    expect(wrapper.text()).toContain('Detecção automática falhou')
    expect(wrapper.text()).toContain('Nenhuma alternativa foi identificada com segurança')
    expect(wrapper.text()).toContain(reason)
    wrapper.unmount()
    queryClient.clear()
  })

  it('hides technical inference details when a detection fails', async () => {
    const failedQueue = {
      ...pendingQueue,
      items: [{
        ...pendingQueue.items[0],
        questions: [{
          ...pendingQueue.items[0].questions[0],
          read_option: null,
          confidence: null,
          uncertainty_reason: 'RuntimeError: model unavailable at /opt/models/stage2/best.pt',
          suggestion_source: 'image_analysis',
          ocr_was_run: false,
        }],
      }],
    }
    const fetchMock = vi.fn((input: string | URL | Request) => {
      const url = String(input)
      if (url.includes('/exams?')) return Promise.resolve(jsonResponse({ items: [exam], total: 1, limit: 100, offset: 0 }))
      if (url.endsWith('/exams/exam-1')) return Promise.resolve(jsonResponse(exam))
      if (url.endsWith('/review-queue')) return Promise.resolve(jsonResponse(failedQueue))
      throw new Error(`Unexpected request ${url}`)
    })
    const { wrapper, queryClient } = await mountReview(fetchMock)

    expect(wrapper.text()).toContain('Detecção automática falhou')
    expect(wrapper.text()).toContain('Não conseguimos confirmar a alternativa marcada. Confira a questão na foto e escolha a resposta.')
    expect(wrapper.text()).not.toContain('RuntimeError')
    expect(wrapper.text()).not.toContain('/opt/models')
    wrapper.unmount()
    queryClient.clear()
  })

  it('labels historical readings whose origin and OCR status were not recorded', async () => {
    const historicalQueue = {
      ...pendingQueue,
      items: [{
        ...pendingQueue.items[0],
        questions: [{
          ...pendingQueue.items[0].questions[0],
          suggestion_source: null,
          ocr_was_run: null,
        }],
      }],
    }
    const fetchMock = vi.fn((input: string | URL | Request) => {
      const url = String(input)
      if (url.includes('/exams?')) return Promise.resolve(jsonResponse({ items: [exam], total: 1, limit: 100, offset: 0 }))
      if (url.endsWith('/exams/exam-1')) return Promise.resolve(jsonResponse(exam))
      if (url.endsWith('/review-queue')) return Promise.resolve(jsonResponse(historicalQueue))
      throw new Error(`Unexpected request ${url}`)
    })
    const { wrapper, queryClient } = await mountReview(fetchMock)

    expect(wrapper.text()).toContain('Não registrada (leitura histórica)')
    expect(wrapper.text()).toContain('OCR executado')
    expect(wrapper.text()).toContain('Informação indisponível')
    wrapper.unmount()
    queryClient.clear()
  })

  it('does not show an OCR reader name when OCR was not run', async () => {
    const noOcrQueue = {
      ...pendingQueue,
      items: [{
        ...pendingQueue.items[0],
        questions: [{
          ...pendingQueue.items[0].questions[0],
          read_option: null,
          ocr_was_run: false,
        }],
      }],
    }
    const fetchMock = vi.fn((input: string | URL | Request) => {
      const url = String(input)
      if (url.includes('/exams?')) return Promise.resolve(jsonResponse({ items: [exam], total: 1, limit: 100, offset: 0 }))
      if (url.endsWith('/exams/exam-1')) return Promise.resolve(jsonResponse(exam))
      if (url.endsWith('/review-queue')) return Promise.resolve(jsonResponse(noOcrQueue))
      throw new Error(`Unexpected request ${url}`)
    })
    const { wrapper, queryClient } = await mountReview(fetchMock)

    expect(wrapper.text()).toContain('OCR não executado')
    expect(wrapper.text()).not.toContain('PaddleOCR v5 (CPU)')
    wrapper.unmount()
    queryClient.clear()
  })

  it('lets a teacher inspect and link a detected region to an unreadable question', async () => {
    const partialQueue = {
      ...pendingQueue,
      items: [{
        ...pendingQueue.items[0],
        coverage_complete: false,
        missing_printed_numbers: [1],
        question_regions: [
          { id: 'region-0001', detected_printed_number: 27, region: [0, 0, 0.5, 0.5] },
          { id: 'region-0002', detected_printed_number: null, region: [0.5, 0.25, 1, 0.75] },
        ],
        questions: [{
          ...pendingQueue.items[0].questions[0],
          printed_number: 27,
          detected_printed_number: null,
          question_located: false,
          question_region: null,
          question_region_id: null,
          read_option: null,
          ocr_was_run: true,
        }],
      }],
    }
    const queues = [partialQueue, partialQueue]
    const fetchMock = vi.fn((input: string | URL | Request, init?: RequestInit) => {
      const url = String(input)
      if (url.includes('/exams?')) return Promise.resolve(jsonResponse({ items: [exam], total: 1, limit: 100, offset: 0 }))
      if (url.endsWith('/exams/exam-1')) return Promise.resolve(jsonResponse(exam))
      if (url.endsWith('/review-queue')) return Promise.resolve(jsonResponse(queues.shift() ?? partialQueue))
      if (url.endsWith('/question-links/1') && init?.method === 'PATCH') {
        return Promise.resolve(jsonResponse({ id: 'submission-1', answers: [] }))
      }
      throw new Error(`Unexpected request ${init?.method ?? 'GET'} ${url}`)
    })
    const { wrapper, queryClient } = await mountReview(fetchMock)

    await wrapper.get('.review-image-viewport img').trigger('load')
    expect(wrapper.text()).toContain('Confira a região desta questão')
    await wrapper.get('.question-region-actions .button-primary').trigger('click')
    await flushPromises()

    const patchCall = fetchMock.mock.calls.find(([url, init]) =>
      String(url).endsWith('/question-links/1') && init?.method === 'PATCH')
    expect(JSON.parse(String(patchCall?.[1]?.body))).toEqual({
      region_id: 'region-0001',
      expected_image_revision: 1,
    })
    expect(wrapper.text()).toContain('Região vinculada. Confira a marca e confirme a resposta.')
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

    expect(wrapper.text()).not.toContain('Motivo da falha')
    expect(wrapper.text()).not.toContain('Marcação muito fraca/rasura')
    expect(wrapper.text()).toContain('PaddleOCR v5 (CPU)')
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

  it('shows a friendly Portuguese message instead of a technical server error', async () => {
    const fetchMock = vi.fn((input: string | URL | Request, init?: RequestInit) => {
      const url = String(input)
      if (url.includes('/exams?')) return Promise.resolve(jsonResponse({ items: [exam], total: 1, limit: 100, offset: 0 }))
      if (url.endsWith('/exams/exam-1')) return Promise.resolve(jsonResponse(exam))
      if (url.endsWith('/review-queue')) return Promise.resolve(jsonResponse(pendingQueue))
      if (url.endsWith('/resolve') && init?.method === 'PATCH') {
        return Promise.resolve(jsonResponse({
          code: 'INTERNAL_ERROR',
          message: 'RuntimeError: stack trace from the inference service',
          details: [],
          request_id: 'request-internal',
        }, 500))
      }
      throw new Error(`Unexpected request ${init?.method ?? 'GET'} ${url}`)
    })
    const { wrapper, queryClient } = await mountReview(fetchMock)

    await wrapper.get('.review-image-viewport img').trigger('load')
    await wrapper.get('button.decision-option').trigger('click')
    await flushPromises()

    const alert = wrapper.get('[role="alert"]')
    expect(alert.text()).toContain('Ocorreu um problema interno durante o processamento. Tente novamente.')
    expect(alert.text()).not.toContain('RuntimeError')
    expect(alert.text()).not.toContain('stack trace')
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
