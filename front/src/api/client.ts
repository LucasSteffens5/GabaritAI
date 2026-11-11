import type { components } from './openapi'

export type ExamPage = components['schemas']['ExamPage']
export type ExamDetail = components['schemas']['ExamDetail']
export type ExamCreate = components['schemas']['ExamCreate']
export type AnswerKeyQuestion = components['schemas']['AnswerKeyQuestionInput']
export type QuestionRead = components['schemas']['QuestionRead']
export type ApiErrorBody = components['schemas']['ErrorResponse']

export type ApiClientError =
  | { kind: 'http'; status: number; body: ApiErrorBody | null }
  | { kind: 'network' | 'timeout' | 'cancelled' | 'invalid-response'; message: string }

const apiBase = import.meta.env.VITE_API_BASE_URL || '/api/v1'

export function resolveImageUrl(imageUrl: string): string {
  const baseUrl = new URL(apiBase, window.location.origin)
  baseUrl.pathname = `${baseUrl.pathname.replace(/\/+$/, '')}/`
  return new URL(imageUrl, baseUrl).toString()
}

function isApiErrorBody(value: unknown): value is ApiErrorBody {
  if (typeof value !== 'object' || value === null) return false
  const body = value as Partial<ApiErrorBody>
  return typeof body.code === 'string' && typeof body.message === 'string' && Array.isArray(body.details)
}

export async function apiRequest<T>(path: string, init: RequestInit = {}): Promise<T> {
  const controller = new AbortController()
  const externalSignal = init.signal
  let timedOut = false
  const abortFromCaller = () => controller.abort()
  externalSignal?.addEventListener('abort', abortFromCaller, { once: true })
  const timer = setTimeout(() => {
    timedOut = true
    controller.abort()
  }, 30_000)

  try {
    const response = await fetch(`${apiBase}${path}`, { ...init, signal: controller.signal })
    if (!response.ok) {
      let body: ApiErrorBody | null = null
      try {
        const parsed: unknown = await response.json()
        if (isApiErrorBody(parsed)) body = parsed
      } catch {
        body = null
      }
      throw { kind: 'http', status: response.status, body } satisfies ApiClientError
    }
    if (response.status === 204) return undefined as T
    const contentType = response.headers.get('content-type') ?? ''
    if (!contentType.includes('application/json')) {
      throw { kind: 'invalid-response', message: 'A resposta do servidor tem formato inválido.' } satisfies ApiClientError
    }
    return (await response.json()) as T
  } catch (error) {
    if (typeof error === 'object' && error !== null && 'kind' in error) throw error
    if (controller.signal.aborted) {
      if (timedOut) throw { kind: 'timeout', message: 'A solicitação excedeu o tempo limite.' } satisfies ApiClientError
      if (externalSignal?.aborted) throw { kind: 'cancelled', message: 'Solicitação cancelada.' } satisfies ApiClientError
    }
    throw { kind: 'network', message: 'Não foi possível conectar ao serviço.' } satisfies ApiClientError
  } finally {
    clearTimeout(timer)
    externalSignal?.removeEventListener('abort', abortFromCaller)
  }
}

export function fetchExams(limit: number, offset: number, signal?: AbortSignal): Promise<ExamPage> {
  const query = new URLSearchParams({ limit: String(limit), offset: String(offset) })
  return apiRequest(`/exams?${query}`, { signal })
}

export function createExam(payload: ExamCreate): Promise<ExamDetail> {
  return apiRequest('/exams', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
}

export function fetchExam(examId: string, signal?: AbortSignal): Promise<ExamDetail> {
  return apiRequest(`/exams/${examId}`, { signal })
}

export function saveAnswerKey(examId: string, questions: AnswerKeyQuestion[]): Promise<ExamDetail> {
  return apiRequest(`/exams/${examId}/answer-key`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ questions }),
  })
}

export function publishExam(examId: string): Promise<ExamDetail> {
  return apiRequest(`/exams/${examId}/publish`, { method: 'POST' })
}
