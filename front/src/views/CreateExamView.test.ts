import { VueQueryPlugin, QueryClient } from '@tanstack/vue-query'
import { flushPromises, mount } from '@vue/test-utils'
import { createMemoryHistory, createRouter } from 'vue-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import CreateExamView from './CreateExamView.vue'

describe('CreateExamView', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('previews the option range and creates an exam before navigating to its detail', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({
      id: '00000000-0000-4000-8000-000000000001',
      title: 'Prova de História',
      total_questions: 12,
      default_options_count: 26,
      status: 'DRAFT',
      created_at: '2026-11-11T12:00:00Z',
      updated_at: '2026-11-11T12:00:00Z',
      questions: [],
    }), { status: 201, headers: { 'content-type': 'application/json' } }))
    vi.stubGlobal('fetch', fetchMock)
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [
        { path: '/', component: { template: '<div />' } },
        { path: '/provas/:id', component: { template: '<div>Detalhe</div>' } },
      ],
    })
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const wrapper = mount(CreateExamView, {
      global: { plugins: [router, [VueQueryPlugin, { queryClient }]] },
    })
    await wrapper.get('input#total-questions').setValue(12)
    await wrapper.get('select#default-options').setValue('26')
    expect(wrapper.text()).toContain('A–Z')
    await wrapper.get('input#exam-title').setValue('Prova de História')
    await wrapper.get('form').trigger('submit')
    await flushPromises()

    expect(JSON.parse(fetchMock.mock.calls[0][1].body as string)).toEqual({
      title: 'Prova de História',
      total_questions: 12,
      default_options_count: 26,
    })
    expect(router.currentRoute.value.fullPath).toBe('/provas/00000000-0000-4000-8000-000000000001')
    wrapper.unmount()
    queryClient.clear()
  })

  it('locks repeated submissions while creation is pending', async () => {
    let resolveRequest: ((response: Response) => void) | undefined
    const fetchMock = vi.fn(() => new Promise<Response>((resolve) => { resolveRequest = resolve }))
    vi.stubGlobal('fetch', fetchMock)
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [
        { path: '/', component: { template: '<div />' } },
        { path: '/provas/:id', component: { template: '<div>Detalhe</div>' } },
      ],
    })
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const wrapper = mount(CreateExamView, {
      global: { plugins: [router, [VueQueryPlugin, { queryClient }]] },
    })
    await wrapper.get('input#exam-title').setValue('Prova única')
    await wrapper.get('form').trigger('submit')
    await wrapper.get('form').trigger('submit')

    expect(fetchMock).toHaveBeenCalledTimes(1)
    expect(wrapper.get('button[type="submit"]').attributes('disabled')).toBeDefined()
    resolveRequest?.(new Response(JSON.stringify({
      id: '00000000-0000-4000-8000-000000000001',
      title: 'Prova única',
      total_questions: 10,
      default_options_count: 4,
      status: 'DRAFT',
      created_at: '2026-11-11T12:00:00Z',
      updated_at: '2026-11-11T12:00:00Z',
      questions: [],
    }), { status: 201, headers: { 'content-type': 'application/json' } }))
    await flushPromises()

    expect(router.currentRoute.value.fullPath).toBe('/provas/00000000-0000-4000-8000-000000000001')
    wrapper.unmount()
    queryClient.clear()
  })

  it('shows a network error and allows an explicit retry', async () => {
    const fetchMock = vi.fn()
      .mockRejectedValueOnce(new Error('network unavailable'))
      .mockResolvedValueOnce(new Response(JSON.stringify({
        id: '00000000-0000-4000-8000-000000000001',
        title: 'Prova recuperada',
        total_questions: 10,
        default_options_count: 4,
        status: 'DRAFT',
        created_at: '2026-11-11T12:00:00Z',
        updated_at: '2026-11-11T12:00:00Z',
        questions: [],
      }), { status: 201, headers: { 'content-type': 'application/json' } }))
    vi.stubGlobal('fetch', fetchMock)
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [
        { path: '/', component: { template: '<div />' } },
        { path: '/provas/:id', component: { template: '<div>Detalhe</div>' } },
      ],
    })
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const wrapper = mount(CreateExamView, {
      global: { plugins: [router, [VueQueryPlugin, { queryClient }]] },
    })
    await wrapper.get('input#exam-title').setValue('Prova recuperada')
    await wrapper.get('form').trigger('submit')
    await flushPromises()

    expect(wrapper.get('[role="alert"]').text()).toContain('Não foi possível conectar ao serviço.')
    await wrapper.get('form').trigger('submit')
    await flushPromises()

    expect(fetchMock).toHaveBeenCalledTimes(2)
    expect(router.currentRoute.value.fullPath).toBe('/provas/00000000-0000-4000-8000-000000000001')
    wrapper.unmount()
    queryClient.clear()
  })
})
