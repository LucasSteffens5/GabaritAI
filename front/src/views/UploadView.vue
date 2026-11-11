<script setup lang="ts">
import { useQuery } from '@tanstack/vue-query'
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  fetchExam,
  fetchExams,
  type ApiClientError,
  type ExamDetail,
  type ExamPage,
} from '../api/client'
import ExamUploadPanel from '../components/upload/ExamUploadPanel.vue'

const route = useRoute()
const router = useRouter()
const examId = computed(() => typeof route.query.examId === 'string' ? route.query.examId : '')
const exams = useQuery<ExamPage, ApiClientError>({
  queryKey: ['upload-exams'],
  queryFn: ({ signal }) => fetchExams(100, 0, signal),
})
const selected = useQuery<ExamDetail, ApiClientError>({
  queryKey: computed(() => ['exam', examId.value]),
  enabled: computed(() => !!examId.value),
  queryFn: ({ queryKey, signal }) => fetchExam(String(queryKey[1]), signal),
})
const publishedExams = computed(() => exams.data.value?.items.filter((item) => item.status === 'PUBLISHED') ?? [])
const selectedUnavailable = computed(() => selected.data.value?.status === 'DRAFT'
  || (selected.error.value?.kind === 'http' && selected.error.value.status === 404))

function selectExam(event: Event) {
  const id = (event.target as HTMLSelectElement).value
  void router.replace({ query: id ? { examId: id } : {} })
}

function errorMessage(error: ApiClientError | null): string {
  if (!error) return 'Não foi possível carregar as provas.'
  if (error.kind === 'http') return error.body?.message ?? 'O servidor não conseguiu carregar as provas.'
  return error.message
}
</script>

<template>
  <section class="page-intro">
    <h1
      id="page-title"
      tabindex="-1"
    >
      Upload/Triagem
    </h1>
    <p>Envie uma foto por aluno e confira quais imagens estão prontas para correção.</p>
  </section>

  <section
    class="content-section exam-picker"
    aria-label="Selecionar prova"
  >
    <label class="form-field">
      Prova publicada
      <select
        :value="examId"
        @change="selectExam"
      >
        <option value="">Selecione uma prova</option>
        <option
          v-for="exam in publishedExams"
          :key="exam.id"
          :value="exam.id"
        >{{ exam.title }}</option>
        <option
          v-if="examId && !publishedExams.some(({ id }) => id === examId)"
          :value="examId"
        >Prova selecionada</option>
      </select>
    </label>
    <p
      v-if="exams.isPending.value"
      role="status"
    >
      Carregando provas…
    </p>
    <div
      v-else-if="exams.isError.value"
      role="alert"
    >
      <p>{{ errorMessage(exams.error.value) }}</p>
      <button
        type="button"
        class="button-secondary"
        @click="exams.refetch()"
      >
        Tentar novamente
      </button>
    </div>
    <p v-else-if="!publishedExams.length">
      Nenhuma prova publicada.
    </p>
  </section>

  <template v-if="examId">
    <p
      v-if="selected.isPending.value"
      role="status"
    >
      Consultando a prova…
    </p>
    <p
      v-else-if="selectedUnavailable"
      role="alert"
    >
      A prova selecionada não está publicada ou não existe.
    </p>
    <div
      v-else-if="selected.isError.value"
      role="alert"
    >
      <p>{{ errorMessage(selected.error.value) }}</p>
      <button
        type="button"
        class="button-secondary"
        @click="selected.refetch()"
      >
        Tentar novamente
      </button>
    </div>
    <ExamUploadPanel
      v-else-if="selected.data.value?.status === 'PUBLISHED'"
      :key="examId"
      :exam-id="examId"
    />
  </template>
</template>
