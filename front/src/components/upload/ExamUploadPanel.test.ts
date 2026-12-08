import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import ExamUploadPanel from './ExamUploadPanel.vue'

function jsonResponse(value: unknown, status = 200): Response {
  return new Response(JSON.stringify(value), {
    status,
    headers: { 'content-type': 'application/json' },
  })
}

const examId = 'exam-1'
const jobId = '00000000-0000-4000-8000-000000000001'
const submission = {
  id: 'submission-1',
  exam_id: examId,
  student_identifier: 'Aluno de teste',
  image_url: '/api/v1/submissions/submission-1/image',
  quality_gate_status: 'APPROVED',
  quality_failure_reasons: [],
  grading_status: 'PENDING_AI',
  final_grade: null,
  created_at: '2026-12-08T12:00:00Z',
  updated_at: '2026-12-08T12:00:00Z',
}
const emptyQueue = { pending_submission_count: 0, pending_question_count: 0, items: [] }
const reviewQueue = {
  pending_submission_count: 1,
  pending_question_count: 1,
  items: [{
    submission_id: submission.id,
    student_identifier: submission.student_identifier,
    image_url: submission.image_url,
    questions: [{
      question_number: 1,
      valid_options: ['A', 'B', 'C', 'D'],
      read_option: null,
      confidence: null,
      uncertainty_reason: 'Nenhuma marca foi localizada.',
    }],
  }],
}

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

describe('ExamUploadPanel', () => {
  it('tracks a persisted grading job and refreshes the review queue after completion', async () => {
    vi.useFakeTimers()
    let jobPollCount = 0
    let queueRequestCount = 0
    const fetchMock = vi.fn(async (input: string | URL | Request, init?: RequestInit) => {
      const url = new URL(String(input), 'http://localhost')
      if (url.pathname.endsWith('/submissions')) {
        return jsonResponse({ items: [submission], total: 1, limit: 20, offset: 0 })
      }
      if (url.pathname.endsWith('/review-queue')) {
        queueRequestCount += 1
        return jsonResponse(queueRequestCount === 1 ? emptyQueue : reviewQueue)
      }
      if (url.pathname.endsWith('/grade-batch') && init?.method === 'POST') {
        return jsonResponse({ id: jobId, status: 'QUEUED' }, 202)
      }
      if (url.pathname.endsWith(`/grading-jobs/${jobId}`)) {
        jobPollCount += 1
        return jsonResponse(jobPollCount === 1
          ? { id: jobId, status: 'RUNNING', processed_count: 1 }
          : {
              id: jobId,
              status: 'COMPLETED',
              processed_count: 1,
              graded_count: 0,
              needs_review_count: 1,
              pending_submission_count: 1,
              pending_question_count: 1,
              error_message: null,
            })
      }
      throw new Error(`Unexpected request ${url.pathname}`)
    })
    vi.stubGlobal('fetch', fetchMock)
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const wrapper = mount(ExamUploadPanel, {
      props: { examId },
      global: {
        plugins: [[VueQueryPlugin, { queryClient }]],
        stubs: { RouterLink: true },
      },
    })

    await flushPromises()
    const gradeButton = wrapper.findAll('button').find((button) =>
      button.text().includes('Corrigir fotos aprovadas'))
    if (!gradeButton) throw new Error('The grading action was not rendered.')
    await gradeButton.trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('1 fotos processadas')
    expect(wrapper.text()).toContain('Corrigindo fotos…')

    await vi.advanceTimersByTimeAsync(1_000)
    await flushPromises()

    expect(wrapper.text()).toContain('1 questões aguardam revisão.')
    expect(wrapper.text()).toContain('Revisão humana pendente')
    expect(queueRequestCount).toBeGreaterThan(1)
    wrapper.unmount()
    queryClient.clear()
  })
})
