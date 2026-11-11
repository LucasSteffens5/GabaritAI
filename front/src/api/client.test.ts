import { afterEach, describe, expect, it, vi } from 'vitest'
import { apiRequest, fetchExams, resolveImageUrl } from './client'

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
