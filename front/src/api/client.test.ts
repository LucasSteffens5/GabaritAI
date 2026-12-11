import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  apiRequest,
  fetchGradingJob,
  fetchExamResults,
  fetchExamResultsSummary,
  fetchExams,
  fetchSubmissionResultDetail,
  resolveImageUrl,
  gradeBatch,
  uploadBatch,
} from './client'

describe('API client', () => {
  afterEach(() => {
    vi.useRealTimers()
    vi.unstubAllGlobals()
  })

  it('fetches a page with typed pagination parameters', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({ items: [], total: 0, limit: 20, offset: 0 }), {
      status: 200,
      headers: { 'content-type': 'application/json' },
    }))
    vi.stubGlobal('fetch', fetchMock)

    await expect(fetchExams(20, 0)).resolves.toEqual({ items: [], total: 0, limit: 20, offset: 0 })
    expect(fetchMock.mock.calls[0][0]).toContain('/exams?limit=20&offset=0')
  })

  it('requests result metrics, filtered pages, and a submission audit detail', async () => {
    const fetchMock = vi.fn().mockImplementation(async () => new Response('{}', {
      status: 200,
      headers: { 'content-type': 'application/json' },
    }))
    vi.stubGlobal('fetch', fetchMock)
    const controller = new AbortController()

    await fetchExamResultsSummary('exam-1', controller.signal)
    await fetchExamResults('exam-1', {
      limit: 20,
      offset: 40,
      status: 'NEEDS_REVIEW',
      q: ' Ana ',
    }, controller.signal)
    await fetchSubmissionResultDetail('submission-1', controller.signal)

    expect(fetchMock.mock.calls.map(([url]) => String(url))).toEqual([
      expect.stringContaining('/exams/exam-1/results-summary'),
      expect.stringContaining('/exams/exam-1/results?limit=20&offset=40&status=NEEDS_REVIEW&q=+Ana+'),
      expect.stringContaining('/submissions/submission-1/detail'),
    ])
    expect(fetchMock.mock.calls.every(([, init]) => init.signal instanceof AbortSignal)).toBe(true)
  })

  it('starts a persistent grading job and polls its status', async () => {
    const job = {
      id: '00000000-0000-4000-8000-000000000001',
      exam_id: '00000000-0000-4000-8000-000000000002',
      status: 'QUEUED',
      processed_count: 0,
      graded_count: 0,
      needs_review_count: 0,
      pending_submission_count: 0,
      pending_question_count: 0,
      error_message: null,
      created_at: '2026-12-08T10:00:00Z',
      updated_at: '2026-12-08T10:00:00Z',
    }
    const fetchMock = vi.fn().mockImplementation(() => Promise.resolve(new Response(JSON.stringify(job), {
      status: 202,
      headers: { 'content-type': 'application/json' },
    })))
    vi.stubGlobal('fetch', fetchMock)

    await expect(gradeBatch(job.exam_id)).resolves.toMatchObject({ id: job.id, status: 'QUEUED' })
    await fetchGradingJob(job.exam_id, job.id)

    expect(fetchMock.mock.calls.map(([url]) => new URL(String(url), 'http://localhost').pathname)).toEqual([
      '/api/v1/exams/00000000-0000-4000-8000-000000000002/grade-batch',
      '/api/v1/exams/00000000-0000-4000-8000-000000000002/grading-jobs/00000000-0000-4000-8000-000000000001',
    ])
    expect(fetchMock.mock.calls.map(([, init]) => init?.method)).toEqual(['POST', undefined])
  })

  it('resolves stored image URLs against the API origin and base path', () => {
    const imagePath = '/api/v1/submissions/00000000-0000-4000-8000-000000000001/image'
    const resolved = new URL(resolveImageUrl(imagePath))
    const apiBase = import.meta.env.VITE_API_BASE_URL || '/api/v1'
    const expectedBase = new URL(apiBase, window.location.origin)

    expect(resolved.origin).toBe(expectedBase.origin)
    expect(resolved.pathname).toBe(imagePath)
    expect(resolveImageUrl('submissions/image.png')).toContain('/api/v1/submissions/image.png')
  })

  it('normalizes non-JSON HTTP errors without exposing the response body', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('<html>failure</html>', { status: 503 })))
    await expect(apiRequest('/exams')).rejects.toMatchObject({ kind: 'http', status: 503, body: null })
  })

  it('classifies malformed successful JSON responses as invalid responses', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('{broken', {
      status: 200,
      headers: { 'content-type': 'application/json' },
    })))

    await expect(apiRequest('/exams')).rejects.toMatchObject({ kind: 'invalid-response' })
  })

  it('normalizes network failures and accepts an empty 204 response', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValueOnce(new TypeError('offline'))
      .mockResolvedValueOnce(new Response(null, { status: 204 })))

    await expect(apiRequest('/exams')).rejects.toMatchObject({ kind: 'network' })
    await expect(apiRequest<void>('/exams/1', { method: 'DELETE' })).resolves.toBeUndefined()
  })

  it('distinguishes a caller cancellation from a timeout', async () => {
    const controller = new AbortController()
    vi.stubGlobal('fetch', vi.fn((_url: string, init: RequestInit) => new Promise((_resolve, reject) => {
      init.signal?.addEventListener('abort', () => reject(new DOMException('Aborted', 'AbortError')), { once: true })
    })))
    const request = apiRequest('/exams', { signal: controller.signal })
    controller.abort()
    await expect(request).rejects.toMatchObject({ kind: 'cancelled' })
  })

  it('aborts requests after the 30 second timeout', async () => {
    vi.useFakeTimers()
    vi.stubGlobal('fetch', vi.fn((_url: string, init: RequestInit) => new Promise((_resolve, reject) => {
      init.signal?.addEventListener('abort', () => reject(new DOMException('Aborted', 'AbortError')), { once: true })
    })))

    const request = expect(apiRequest('/exams')).rejects.toMatchObject({ kind: 'timeout' })
    await vi.advanceTimersByTimeAsync(30_000)

    await request
  })
})

describe('multipart upload requests', () => {
  class FakeXMLHttpRequest {
    static latest: FakeXMLHttpRequest
    upload: { onprogress: ((event: ProgressEvent) => void) | null; onload: (() => void) | null } = {
      onprogress: null,
      onload: null,
    }
    responseType = ''
    timeout = 0
    status = 200
    response: unknown = { items: [], errors: [] }
    onload: (() => void) | null = null
    onerror: (() => void) | null = null
    ontimeout: (() => void) | null = null
    onabort: (() => void) | null = null
    onloadend: (() => void) | null = null
    body: FormData | null = null
    opened: { method: string; url: string } | null = null

    constructor() {
      FakeXMLHttpRequest.latest = this
    }

    open(method: string, url: string) {
      this.opened = { method, url }
    }

    send(body: FormData) {
      this.body = body
    }

    abort() {
      this.onabort?.()
      this.onloadend?.()
    }

    complete() {
      this.onload?.()
      this.onloadend?.()
    }
  }

  it('pairs repeated image and identifier parts and reports transfer progress', async () => {
    const originalXhr = globalThis.XMLHttpRequest
    vi.stubGlobal('XMLHttpRequest', FakeXMLHttpRequest as unknown as typeof XMLHttpRequest)
    const imageA = new File(['a'], 'a.png', { type: 'image/png' })
    const imageB = new File(['b'], 'b.png', { type: 'image/png' })
    const progress: { phase: string; percent?: number | null }[] = []
    const controller = new AbortController()

    const response = uploadBatch(
      'exam-1',
      [
        { image: imageA, studentIdentifier: 'A' },
        { image: imageB, studentIdentifier: 'B' },
      ],
      (value) => progress.push(value),
      controller.signal,
    )
    const request = FakeXMLHttpRequest.latest
    expect(request.opened).toMatchObject({ method: 'POST', url: expect.stringContaining('/exams/exam-1/submissions/batch') })
    expect(request.body?.getAll('images')).toHaveLength(2)
    expect(request.body?.getAll('student_identifiers')).toEqual(['A', 'B'])
    request.upload.onprogress?.({ lengthComputable: true, loaded: 50, total: 100 } as ProgressEvent)
    request.upload.onprogress?.({ lengthComputable: false, loaded: 50, total: 0 } as ProgressEvent)
    request.upload.onload?.()
    request.complete()

    await expect(response).resolves.toEqual({ items: [], errors: [] })
    expect(progress).toContainEqual({ phase: 'uploading', percent: 50 })
    expect(progress).toContainEqual({ phase: 'uploading', percent: null })
    expect(progress).toContainEqual({ phase: 'validating' })
    vi.stubGlobal('XMLHttpRequest', originalXhr)
  })
})
