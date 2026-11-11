<script setup lang="ts">
import { useQuery } from '@tanstack/vue-query'
import { computed, ref } from 'vue'
import { fetchExams, type ApiClientError, type ExamPage } from '../api/client'

const offset = ref(0)
const limit = 20
const examsQuery = useQuery<ExamPage, ApiClientError>({
  queryKey: computed(() => ['exams', { limit, offset: offset.value }]),
  queryFn: ({ signal }) => fetchExams(limit, offset.value, signal),
})
const page = computed(() => examsQuery.data.value)
const isPending = computed(() => examsQuery.isPending.value)
const isError = computed(() => examsQuery.isError.value)
const isFetching = computed(() => examsQuery.isFetching.value)
const queryError = computed(() => examsQuery.error.value)

function retryQuery() {
  void examsQuery.refetch()
}

function errorMessage(error: ApiClientError | null): string {
  if (!error) return 'Não foi possível carregar as provas.'
  if (error.kind === 'http') return error.body?.message ?? 'O serviço não conseguiu carregar as provas.'
  return error.message
}

const hasPrevious = computed(() => offset.value > 0)
const hasNext = computed(() => (page.value?.total ?? 0) > offset.value + limit)
</script>

<template>
  <section class="page-intro">
    <p class="eyebrow">
      Correção de provas
    </p>
    <h1
      id="page-title"
      tabindex="-1"
    >
      Provas
    </h1>
    <p>Consulte os gabaritos cadastrados e acompanhe seu estado.</p>
  </section>

  <section
    class="content-section"
    aria-labelledby="exams-heading"
  >
    <div class="section-heading">
      <h2 id="exams-heading">
        Todas as provas
      </h2>
      <span
        v-if="page"
        class="muted-copy"
      >{{ page.total }} no total</span>
    </div>

    <div
      v-if="isPending"
      class="state-panel"
      aria-busy="true"
    >
      <span
        class="status-icon"
        aria-hidden="true"
      >◌</span>
      <p>Carregando provas</p>
    </div>

    <div
      v-else-if="isError && !page"
      class="state-panel"
      role="alert"
    >
      <span
        class="status-icon"
        aria-hidden="true"
      >!</span>
      <p>{{ errorMessage(queryError) }}</p>
      <button
        class="button-primary"
        type="button"
        @click="retryQuery"
      >
        Tentar novamente
      </button>
    </div>

    <div
      v-else-if="page && page.items.length === 0"
      class="state-panel"
    >
      <p>Nenhuma prova cadastrada.</p>
      <RouterLink
        class="button-primary"
        to="/provas/novo"
      >
        Novo Gabarito
      </RouterLink>
    </div>

    <template v-else>
      <ul
        class="exam-list"
        :aria-busy="isFetching"
      >
        <li
          v-for="exam in page?.items ?? []"
          :key="exam.id"
          class="exam-row"
        >
          <div>
            <h3>
              <RouterLink :to="`/provas/${exam.id}`">
                {{ exam.title }}
              </RouterLink>
            </h3>
            <p>{{ exam.total_questions }} questões</p>
          </div>
          <span class="exam-status">{{ exam.status === 'PUBLISHED' ? 'Publicada' : 'Rascunho' }}</span>
        </li>
      </ul>
      <div
        v-if="isError"
        class="refresh-error"
        role="status"
      >
        Não foi possível atualizar esta página. Seus dados atuais continuam visíveis.
        <button
          class="text-button"
          type="button"
          @click="retryQuery"
        >
          Tentar novamente
        </button>
      </div>
      <nav
        class="pagination"
        aria-label="Paginação das provas"
      >
        <button
          class="button-secondary"
          type="button"
          :disabled="!hasPrevious || isFetching"
          @click="offset = Math.max(0, offset - limit)"
        >
          Anterior
        </button>
        <span class="muted-copy">{{ offset + 1 }}–{{ Math.min(offset + limit, page?.total ?? 0) }} de {{ page?.total ?? 0 }}</span>
        <button
          class="button-secondary"
          type="button"
          :disabled="!hasNext || isFetching"
          @click="offset += limit"
        >
          Próxima
        </button>
      </nav>
    </template>
  </section>
</template>
