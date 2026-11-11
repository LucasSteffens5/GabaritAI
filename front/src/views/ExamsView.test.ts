import { VueQueryPlugin, QueryClient } from '@tanstack/vue-query'
import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import ExamsView from './ExamsView.vue'

function mountExamsView() {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const wrapper = mount(ExamsView, {
    global: {
      plugins: [[VueQueryPlugin, { queryClient }]],
      stubs: { RouterLink: { template: '<a><slot /></a>' } },
    },
  })
  return { wrapper, queryClient }
}

describe('ExamsView', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('shows loading before rendering an empty response', async () => {
    let resolveRequest: ((response: Response) => void) | undefined
    vi.stubGlobal('fetch', vi.fn(() => new Promise<Response>((resolve) => { resolveRequest = resolve })))
    const { wrapper, queryClient } = mountExamsView()

    expect(wrapper.text()).toContain('Carregando provas')
    resolveRequest?.(new Response(JSON.stringify({ items: [], total: 0, limit: 20, offset: 0 }), {
      status: 200,
      headers: { 'content-type': 'application/json' },
    }))
    await flushPromises()

    expect(wrapper.text()).toContain('Nenhuma prova cadastrada.')
    queryClient.clear()
    wrapper.unmount()
  })

  it('renders escaped exam content and its state', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({
      items: [{
        id: '00000000-0000-4000-8000-000000000001',
        title: '<script>não executar</script>',
        total_questions: 5,
        default_options_count: 4,
        status: 'DRAFT',
        created_at: '2026-11-10T12:00:00Z',
        updated_at: '2026-11-10T12:00:00Z',
      }],
      total: 1,
      limit: 20,
      offset: 0,
    }), { status: 200, headers: { 'content-type': 'application/json' } })))
    const { wrapper, queryClient } = mountExamsView()
    await flushPromises()

    expect(wrapper.text()).toContain('<script>não executar</script>')
    expect(wrapper.find('script').exists()).toBe(false)
    expect(wrapper.text()).toContain('5 questões')
    expect(wrapper.text()).toContain('Rascunho')
    queryClient.clear()
    wrapper.unmount()
  })

  it('shows a retry action after an API error and recovers on explicit retry', async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(new Response(JSON.stringify({
        code: 'DEPENDENCY_UNAVAILABLE',
        message: 'Serviço temporariamente indisponível.',
        details: [],
        request_id: 'test-request',
      }), { status: 503, headers: { 'content-type': 'application/json' } }))
      .mockResolvedValueOnce(new Response(JSON.stringify({
        items: [{
          id: '00000000-0000-4000-8000-000000000002',
          title: 'Prova recuperada',
          total_questions: 2,
          default_options_count: 4,
          status: 'DRAFT',
          created_at: '2026-11-10T12:00:00Z',
          updated_at: '2026-11-10T12:00:00Z',
        }],
        total: 1,
        limit: 20,
        offset: 0,
      }), { status: 200, headers: { 'content-type': 'application/json' } }))
    vi.stubGlobal('fetch', fetchMock)
    const { wrapper, queryClient } = mountExamsView()
    await flushPromises()

    expect(wrapper.get('[role="alert"]').text()).toContain('Serviço temporariamente indisponível.')
    await wrapper.get('button').trigger('click')
    await flushPromises()

    expect(wrapper.text()).toContain('Prova recuperada')
    expect(fetchMock).toHaveBeenCalledTimes(2)
    queryClient.clear()
    wrapper.unmount()
  })

  it('loads a new page without presenting rows from the previous offset', async () => {
    const firstItems = Array.from({ length: 20 }, (_, index) => ({
      id: `00000000-0000-4000-8000-${String(index + 1).padStart(12, '0')}`,
      title: `Prova ${index + 1}`,
      total_questions: 2,
      default_options_count: 4,
      status: 'DRAFT',
      created_at: '2026-11-10T12:00:00Z',
      updated_at: '2026-11-10T12:00:00Z',
    }))
    let resolveNextPage: ((response: Response) => void) | undefined
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(new Response(JSON.stringify({
        items: firstItems,
        total: 21,
        limit: 20,
        offset: 0,
      }), { status: 200, headers: { 'content-type': 'application/json' } }))
      .mockImplementationOnce(() => new Promise<Response>((resolve) => { resolveNextPage = resolve }))
    vi.stubGlobal('fetch', fetchMock)
    const { wrapper, queryClient } = mountExamsView()
    await flushPromises()
    const currentTitles = () => wrapper.findAll('.exam-row h3').map((row) => row.text())

    expect(currentTitles()).toContain('Prova 1')
    await wrapper.findAll('button')[1].trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('Carregando provas')
    expect(currentTitles()).toEqual([])

    resolveNextPage?.(new Response(JSON.stringify({
      items: [{
        id: '00000000-0000-4000-8000-000000000021',
        title: 'Prova 21',
        total_questions: 2,
        default_options_count: 4,
        status: 'PUBLISHED',
        created_at: '2026-11-10T12:00:00Z',
        updated_at: '2026-11-10T12:00:00Z',
      }],
      total: 21,
      limit: 20,
      offset: 20,
    }), { status: 200, headers: { 'content-type': 'application/json' } }))
    await flushPromises()

    expect(currentTitles()).toEqual(['Prova 21'])
    queryClient.clear()
    wrapper.unmount()
  })
})
