<script setup lang="ts">
import { useIsFetching, useIsMutating } from '@tanstack/vue-query'
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { RouterLink, RouterView, useRoute } from 'vue-router'
import { routeLoadError } from './route-load-error'

const menuOpen = ref(false)
const menuButton = ref<HTMLButtonElement>()
const routeErrorHeading = ref<HTMLElement>()
const isFetching = useIsFetching()
const isMutating = useIsMutating()
const route = useRoute()
const links = [
  { label: 'Provas', to: '/provas' },
  { label: 'Novo Gabarito', to: '/provas/novo' },
  { label: 'Upload/Triagem', to: '/upload' },
  { label: 'Revisão Manual', to: '/revisao' },
  { label: 'Resultados', to: '/resultados' },
]

function closeMenu(returnFocus = false) {
  menuOpen.value = false
  if (returnFocus) menuButton.value?.focus()
}

function onKeydown(event: KeyboardEvent) {
  if (event.key === 'Escape' && menuOpen.value) closeMenu(true)
}

onMounted(() => window.addEventListener('keydown', onKeydown))
onBeforeUnmount(() => window.removeEventListener('keydown', onKeydown))

watch(routeLoadError, (hasError) => {
  if (hasError) void nextTick(() => routeErrorHeading.value?.focus())
})

function reloadFailedRoute() {
  window.location.reload()
}

function isActive(to: string): boolean {
  return route.path === to
}

function skipToContent() {
  const content = document.getElementById('app-content')
  if (!content) return
  content.focus()
  window.history.replaceState(null, '', `${window.location.pathname}${window.location.search}#${content.id}`)
}
</script>

<template>
  <a
    class="skip-link"
    href="#app-content"
    @click.prevent="skipToContent"
  >Pular para o conteúdo</a>
  <header class="global-header">
    <div class="nav-inner">
      <RouterLink
        class="brand"
        to="/provas"
        aria-label="GabaritAI, início"
      >
        GabaritAI
      </RouterLink>
      <button
        ref="menuButton"
        class="menu-toggle"
        type="button"
        aria-controls="primary-navigation"
        :aria-expanded="menuOpen"
        @click="menuOpen = !menuOpen"
      >
        <span
          class="menu-icon"
          aria-hidden="true"
        >{{ menuOpen ? '×' : '☰' }}</span>
        <span>{{ menuOpen ? 'Fechar menu' : 'Abrir menu' }}</span>
      </button>
      <nav
        id="primary-navigation"
        class="primary-navigation"
        :class="{ 'is-open': menuOpen }"
        aria-label="Navegação principal"
      >
        <RouterLink
          v-for="link in links"
          :key="link.to"
          :to="link.to"
          :aria-current="isActive(link.to) ? 'page' : undefined"
          @click="closeMenu()"
        >
          {{ link.label }}
        </RouterLink>
      </nav>
    </div>
  </header>
  <div
    v-if="isFetching + isMutating > 0"
    class="network-indicator"
    role="status"
    aria-live="polite"
  >
    Atualizando dados
  </div>
  <main
    id="app-content"
    class="page-container"
    tabindex="-1"
  >
    <section
      v-if="routeLoadError"
      class="state-panel route-error"
      role="alert"
      aria-labelledby="route-error-heading"
    >
      <span
        class="status-icon"
        aria-hidden="true"
      >!</span>
      <h1
        id="route-error-heading"
        ref="routeErrorHeading"
        tabindex="-1"
      >
        Não foi possível abrir esta página
      </h1>
      <p>A página não foi carregada. Recarregue para tentar novamente.</p>
      <button
        class="button-primary"
        type="button"
        @click="reloadFailedRoute"
      >
        Recarregar página
      </button>
    </section>
    <RouterView v-else />
  </main>
</template>
