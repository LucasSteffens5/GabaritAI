import { createRouter, createWebHistory } from 'vue-router'
import { clearRouteLoadError, setRouteLoadError } from './route-load-error'

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', redirect: '/provas' },
    { path: '/provas', component: () => import('./views/ExamsView.vue'), meta: { title: 'Provas' } },
    { path: '/provas/novo', component: () => import('./views/CreateExamView.vue'), meta: { title: 'Nova Prova' } },
    { path: '/provas/:id', component: () => import('./views/ExamDetailView.vue'), meta: { title: 'Gabarito' } },
    { path: '/upload', component: () => import('./views/FutureView.vue'), meta: { title: 'Upload/Triagem', purpose: 'Envie fotos de provas para a avaliação de qualidade.' } },
    { path: '/revisao', component: () => import('./views/FutureView.vue'), meta: { title: 'Revisão Manual', purpose: 'Confira marcações que precisam de revisão.' } },
    { path: '/resultados', component: () => import('./views/FutureView.vue'), meta: { title: 'Resultados', purpose: 'Consulte as correções das provas.' } },
    { path: '/:pathMatch(.*)*', component: () => import('./views/NotFoundView.vue'), meta: { title: 'Página não encontrada' } },
  ],
  scrollBehavior(_to, _from, savedPosition) {
    return savedPosition ?? { top: 0 }
  },
})

router.afterEach((to) => {
  clearRouteLoadError()
  document.title = `${String(to.meta.title ?? 'GabaritAI')} | GabaritAI`
  requestAnimationFrame(() => document.querySelector<HTMLElement>('#page-title')?.focus())
})

router.onError(() => {
  setRouteLoadError()
})
