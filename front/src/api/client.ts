import type { components } from './openapi'

export type ExamPage = components['schemas']['ExamPage']
export type ExamDetail = components['schemas']['ExamDetail']
export type ExamCreate = components['schemas']['ExamCreate']
export type AnswerKeyQuestion = components['schemas']['AnswerKeyQuestionInput']
export type QuestionRead = components['schemas']['QuestionRead']
export type ApiErrorBody = components['schemas']['ErrorResponse']
export type GradingJob = components['schemas']['GradingJobRead']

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

export async function apiRequest<T>(
  path: string,
  init: RequestInit = {},
  timeoutMs = 30_000,
): Promise<T> {
  const controller = new AbortController()
  const externalSignal = init.signal
  let timedOut = false
  const abortFromCaller = () => controller.abort()
  externalSignal?.addEventListener('abort', abortFromCaller, { once: true })
  const timer = setTimeout(() => {
    timedOut = true
    controller.abort()
  }, timeoutMs)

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
    if (!/^application\/(?:[\w.-]+\+)?json(?:\s*;|$)/i.test(contentType)) {
      throw { kind: 'invalid-response', message: 'A resposta do servidor tem formato inválido.' } satisfies ApiClientError
    }
    try {
      return (await response.json()) as T
    } catch {
      throw { kind: 'invalid-response', message: 'A resposta do servidor tem formato inválido.' } satisfies ApiClientError
    }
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

export type SubmissionSummary = components['schemas']['SubmissionSummary']
export type SubmissionDetail = components['schemas']['SubmissionDetail']
export type ExamResultsSummary = components['schemas']['ExamResultsSummary']
export type ExamResultItem = components['schemas']['ExamResultItem']
export type ExamResultsPage = components['schemas']['ExamResultsPage']
export type SubmissionResultDetail = components['schemas']['SubmissionResultDetail']
export type ResultQuestion = components['schemas']['ResultQuestion']
export type ResultStatus = ExamResultItem['status']
export type SubmissionPage = components['schemas']['SubmissionPage']
export type BatchSubmissionResult = components['schemas']['BatchSubmissionResult']
export type ReviewQueue = components['schemas']['ReviewQueue']
export type ReviewQueueItem = components['schemas']['ReviewQueueItem']
export type ReviewQuestion = components['schemas']['ReviewQuestion']
export type DetectedQuestionRegion = components['schemas']['DetectedQuestionRegion']
export type ManualDecision = components['schemas']['ResolveAnswer']['decision']
export type QualityOverrideRequest = components['schemas']['QualityOverrideRequest']
export type QuestionLinkRequest = components['schemas']['QuestionLinkRequest']

export interface ExamResultsQuery {
  limit: number
  offset: number
  status?: ResultStatus
  q?: string
}

export function fetchExamResultsSummary(
  examId: string,
  signal?: AbortSignal,
): Promise<ExamResultsSummary> {
  return apiRequest(`/exams/${examId}/results-summary`, { signal })
}

export function fetchExamResults(
  examId: string,
  filters: ExamResultsQuery,
  signal?: AbortSignal,
): Promise<ExamResultsPage> {
  const query = new URLSearchParams({ limit: String(filters.limit), offset: String(filters.offset) })
  if (filters.status) query.set('status', filters.status)
  if (filters.q) query.set('q', filters.q)
  return apiRequest(`/exams/${examId}/results?${query}`, { signal })
}

export function fetchSubmissionResultDetail(
  submissionId: string,
  signal?: AbortSignal,
): Promise<SubmissionResultDetail> {
  return apiRequest(`/submissions/${submissionId}/detail`, { signal })
}

export interface BatchUploadEntry {
  image: File
  studentIdentifier: string
}

export type UploadProgress =
  | { phase: 'uploading'; percent: number | null }
  | { phase: 'validating' }

function uploadRequest<T>(
  method: 'POST' | 'PATCH',
  path: string,
  form: FormData,
  onProgress: (progress: UploadProgress) => void,
  signal: AbortSignal,
): Promise<T> {
  return new Promise((resolve, reject) => {
    const request = new XMLHttpRequest()
    const cancel = () => request.abort()
    const cancelled = { kind: 'cancelled', message: 'Solicitação cancelada.' } satisfies ApiClientError

    if (signal.aborted) {
      reject(cancelled)
      return
    }

    request.open(method, `${apiBase}${path}`)
    request.responseType = 'json'
    request.timeout = 120_000
    request.upload.onprogress = (event) => {
      const percent = event.lengthComputable && event.total > 0
        ? Math.floor(event.loaded / event.total * 100)
        : null
      onProgress({ phase: 'uploading', percent })
    }
    request.upload.onload = () => onProgress({ phase: 'validating' })
    request.onload = () => {
      const body: unknown = request.response
      if (request.status < 200 || request.status >= 300) {
        reject({
          kind: 'http',
          status: request.status,
          body: isApiErrorBody(body) ? body : null,
        } satisfies ApiClientError)
        return
      }
      if (typeof body !== 'object' || body === null) {
        reject({
          kind: 'invalid-response',
          message: 'A resposta do servidor tem formato inválido.',
        } satisfies ApiClientError)
        return
      }
      resolve(body as T)
    }
    request.onerror = () => reject({
      kind: 'network',
      message: 'Não foi possível conectar ao serviço.',
    } satisfies ApiClientError)
    request.ontimeout = () => reject({
      kind: 'timeout',
      message: 'A solicitação excedeu o tempo limite.',
    } satisfies ApiClientError)
    request.onabort = () => reject(cancelled)
    request.onloadend = () => signal.removeEventListener('abort', cancel)
    signal.addEventListener('abort', cancel, { once: true })
    onProgress({ phase: 'uploading', percent: 0 })
    request.send(form)
  })
}

export function uploadBatch(
  examId: string,
  entries: readonly BatchUploadEntry[],
  onProgress: (progress: UploadProgress) => void,
  signal: AbortSignal,
): Promise<BatchSubmissionResult> {
  const form = new FormData()
  for (const { image, studentIdentifier } of entries) {
    form.append('images', image)
    form.append('student_identifiers', studentIdentifier)
  }
  return uploadRequest(
    'POST',
    `/exams/${examId}/submissions/batch`,
    form,
    onProgress,
    signal,
  )
}

export function replaceSubmissionImage(
  submissionId: string,
  image: File,
  onProgress: (progress: UploadProgress) => void,
  signal: AbortSignal,
  expectedImageRevision?: number,
): Promise<SubmissionDetail> {
  const form = new FormData()
  form.append('image', image)
  const query = expectedImageRevision === undefined
    ? ''
    : `?expected_image_revision=${expectedImageRevision}`
  return uploadRequest(
    'PATCH',
    `/submissions/${submissionId}/replace-image${query}`,
    form,
    onProgress,
    signal,
  )
}

export function approveSubmissionQuality(
  submissionId: string,
  payload: QualityOverrideRequest,
): Promise<SubmissionSummary> {
  return apiRequest(`/submissions/${submissionId}/quality-override`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
}

export function fetchSubmissions(
  examId: string,
  offset: number,
  signal?: AbortSignal,
): Promise<SubmissionPage> {
  const query = new URLSearchParams({ limit: '20', offset: String(offset) })
  return apiRequest(`/exams/${examId}/submissions?${query}`, { signal })
}

export function deleteSubmission(
  submissionId: string,
  signal?: AbortSignal,
): Promise<void> {
  return apiRequest(`/submissions/${submissionId}`, { method: 'DELETE', signal })
}

export function gradeBatch(examId: string): Promise<GradingJob> {
  return apiRequest(`/exams/${examId}/grade-batch`, { method: 'POST' })
}

export function fetchGradingJob(
  examId: string,
  jobId: string,
  signal?: AbortSignal,
): Promise<GradingJob> {
  return apiRequest(`/exams/${examId}/grading-jobs/${jobId}`, { signal })
}

export function fetchReviewQueue(examId: string, signal?: AbortSignal): Promise<ReviewQueue> {
  return apiRequest(`/exams/${examId}/review-queue`, { signal })
}

export function resolveAnswer(
  submissionId: string,
  questionNumber: number,
  decision: ManualDecision,
): Promise<SubmissionDetail> {
  return apiRequest(`/submissions/${submissionId}/answers/${questionNumber}/resolve`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ decision }),
  })
}

export function linkQuestionToRegion(
  submissionId: string,
  questionNumber: number,
  payload: QuestionLinkRequest,
): Promise<SubmissionDetail> {
  return apiRequest(`/submissions/${submissionId}/question-links/${questionNumber}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
}
