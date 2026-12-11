import { VueQueryPlugin, QueryClient } from '@tanstack/vue-query'
import { flushPromises, mount } from '@vue/test-utils'
import { createMemoryHistory, createRouter, RouterView } from 'vue-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import ResultsView from './ResultsView.vue'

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

const summary = {
  total_submissions: 3,
  graded_count: 1,
  rejected_count: 1,
  needs_review_count: 1,
  average_grade: 8,
  highest_grade: 8,
  lowest_grade: 8,
}

const graded = {
  id: 'submission-1',
  student_identifier: 'Ana Silva',
  status: 'GRADED',
  final_grade: 8,
  correct_count: 1,
  total_questions: 1,
  percentage: 100,
}

const review = { ...graded, id: 'submission-2', student_identifier: 'Bruno', status: 'NEEDS_REVIEW', final_grade: null, correct_count: null, percentage: null }
const rejected = { ...graded, id: 'submission-3', student_identifier: 'Camila', status: 'REJECTED', final_grade: null, correct_count: null, percentage: null }

const detail = {
  ...graded,
  exam_id: 'exam-1',
  image_url: '/api/v1/submissions/submission-1/image',
  quality_gate_status: 'APPROVED',
  quality_failure_reasons: [],
  grading_status: 'GRADED',
  created_at: '2026-11-11T12:00:00Z',
  updated_at: '2026-11-11T12:00:00Z',
  questions: [{ question_number: 1, read_option: 'A', manual_override: 'B', effective_option: 'B', correct_option: 'B', is_correct: true, confidence: 0.95, uncertainty_reason: null, model_version: 'stage1:stage2' }],
}

function jsonResponse(value: unknown): Response {
  return new Response(JSON.stringify(value), {
    status: 200,
    headers: { 'content-type': 'application/json' },
  })
}

async function mountResults(fetchMock: ReturnType<typeof vi.fn>) {
  Object.defineProperty(HTMLDialogElement.prototype, 'showModal', {
    configurable: true,
    value(this: HTMLDialogElement) { this.setAttribute('open', '') },
  })
  Object.defineProperty(HTMLDialogElement.prototype, 'close', {
    configurable: true,
    value(this: HTMLDialogElement) {
      this.removeAttribute('open')
      this.dispatchEvent(new Event('close'))
    },
  })
  vi.stubGlobal('fetch', fetchMock)
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/resultados', component: ResultsView }],
  })
  await router.push('/resultados?examId=exam-1')
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const wrapper = mount(RouterView, {
    global: { plugins: [router, [VueQueryPlugin, { queryClient }]] },
  })
  await flushPromises()
  return { wrapper, queryClient }
}

afterEach(() => vi.unstubAllGlobals())

describe('ResultsView', () => {
  it('keeps whole-exam metrics while filtering and opens the auditable detail', async () => {
    const fetchMock = vi.fn(async (input: string | URL | Request) => {
      const url = new URL(String(input), 'http://localhost')
      if (url.pathname === '/api/v1/exams') return jsonResponse({ items: [exam], total: 1, limit: 100, offset: 0 })
      if (url.pathname === '/api/v1/exams/exam-1') return jsonResponse(exam)
      if (url.pathname.endsWith('/results-summary')) return jsonResponse(summary)
      if (url.pathname.endsWith('/results')) {
        return jsonResponse({ items: url.searchParams.get('status') ? [review] : [graded, review, rejected], total: url.searchParams.get('status') ? 1 : 3, limit: 20, offset: 0 })
      }
      if (url.pathname.endsWith('/detail')) {
        if (url.pathname.includes('submission-3')) {
          return jsonResponse({
            ...detail,
            id: 'submission-3',
            student_identifier: 'Camila',
            status: 'REJECTED',
            quality_gate_status: 'REJECTED',
            quality_failure_reasons: ['TOO_DARK', 'NEW_MACHINE_CODE'],
            grading_status: 'PENDING_AI',
            final_grade: null,
            correct_count: null,
            percentage: null,
            questions: [],
          })
        }
        return jsonResponse(url.pathname.includes('submission-2') ? {
          ...detail,
          id: 'submission-2',
          student_identifier: 'Bruno',
          status: 'NEEDS_REVIEW',
          grading_status: 'NEEDS_REVIEW',
          final_grade: null,
          correct_count: null,
          percentage: null,
          questions: [{ question_number: 1, read_option: null, manual_override: null, effective_option: null, correct_option: 'B', is_correct: null, confidence: null, uncertainty_reason: 'RuntimeError: response mark missing at /opt/models/stage2/best.pt', model_version: 'stage1:stage2' }],
        } : detail)
      }
      throw new Error(`Unexpected request ${url.pathname}`)
    })
    const { wrapper, queryClient } = await mountResults(fetchMock)

    expect(wrapper.text()).toContain('3')
    expect(wrapper.text()).toContain('Média da turma')
    expect(wrapper.text()).toContain('Ana Silva')
    await wrapper.get('select[aria-label="Filtrar por status"]').setValue('NEEDS_REVIEW')
    await flushPromises()
    expect(wrapper.text()).toContain('Bruno')
    expect(wrapper.text()).not.toContain('Ana Silva')
    expect(wrapper.text()).toContain('3')

    await wrapper.get('button[aria-label="Ver espelho de Bruno"]').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('Aguardando revisão')
    expect(wrapper.text()).toContain('Resposta considerada: Sem leitura')
    expect(wrapper.text()).toContain('Não conseguimos confirmar a alternativa marcada. Confira a questão na foto e escolha a resposta.')
    expect(wrapper.text()).not.toContain('RuntimeError')
    expect(wrapper.text()).not.toContain('/opt/models')
    await wrapper.get('button.result-dialog-close').trigger('click')
    await flushPromises()
    await wrapper.get('select[aria-label="Filtrar por status"]').setValue('')
    await flushPromises()
    await wrapper.get('button[aria-label="Ver espelho de Ana Silva"]').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('Revisada manualmente')
    expect(wrapper.text()).toContain('Resposta considerada: B')
    expect(wrapper.text()).toContain('Gabarito: B')
    expect(wrapper.text()).toContain('Pesos usados: stage1 · stage2')
    await wrapper.get('button.result-dialog-close').trigger('click')
    await flushPromises()
    await wrapper.get('button[aria-label="Ver espelho de Camila"]').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('Muito escura')
    expect(wrapper.text()).toContain('Não foi possível avaliar a qualidade da foto')
    expect(wrapper.text()).not.toContain('NEW_MACHINE_CODE')
    wrapper.unmount()
    queryClient.clear()
  })

  it('recovers from a detail request failure and keeps questions visible when the photo fails', async () => {
    let detailAttempts = 0
    const fetchMock = vi.fn(async (input: string | URL | Request) => {
      const url = new URL(String(input), 'http://localhost')
      if (url.pathname === '/api/v1/exams') return jsonResponse({ items: [exam], total: 1, limit: 100, offset: 0 })
      if (url.pathname === '/api/v1/exams/exam-1') return jsonResponse(exam)
      if (url.pathname.endsWith('/results-summary')) return jsonResponse(summary)
      if (url.pathname.endsWith('/results')) return jsonResponse({ items: [graded], total: 1, limit: 20, offset: 0 })
      if (url.pathname.endsWith('/detail')) {
        detailAttempts += 1
        if (detailAttempts === 1) {
          return new Response(JSON.stringify({
            code: 'DEPENDENCY_UNAVAILABLE',
            message: 'Serviço temporariamente indisponível.',
            details: [],
            request_id: 'request-1',
          }), { status: 503, headers: { 'content-type': 'application/json' } })
        }
        return jsonResponse(detail)
      }
      throw new Error(`Unexpected request ${url.pathname}`)
    })
    const { wrapper, queryClient } = await mountResults(fetchMock)

    await wrapper.get('button[aria-label="Ver espelho de Ana Silva"]').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('Serviço temporariamente indisponível.')
    await wrapper.get('dialog button.button-primary').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('Questão 1')

    await wrapper.get('.result-photo').trigger('error')
    expect(wrapper.text()).toContain('Não foi possível carregar a foto da prova.')
    expect(wrapper.text()).toContain('Questão 1')
    await wrapper.get('button.button-secondary').trigger('click')
    expect(wrapper.find('.result-photo').exists()).toBe(true)
    wrapper.unmount()
    queryClient.clear()
  })
})
