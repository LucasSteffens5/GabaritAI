<script setup lang="ts">
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { computed, ref, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import {
  fetchExam,
  publishExam,
  saveAnswerKey,
  type ApiClientError,
  type ExamDetail,
  type QuestionRead,
} from '../api/client'
import { userFriendlyApiError } from '../api/error-messages'

const route = useRoute()
const queryClient = useQueryClient()
const examId = computed(() => String(route.params.id))
const draftQuestions = ref<QuestionRead[]>([])
const loadedExamId = ref<string | null>(null)
const savedSnapshot = ref('')
const liveMessage = ref('')
const examQueryKey = computed(() => ['exam', examId.value] as const)

function snapshot(questions: readonly QuestionRead[]): string {
  return JSON.stringify(questions.map(({ question_number, printed_number, options_count, answer_key }) => ({
    question_number,
    printed_number,
    options_count,
    answer_key,
  })))
}

const examQuery = useQuery<ExamDetail, ApiClientError>({
  queryKey: examQueryKey,
  queryFn: ({ queryKey, signal }) => fetchExam(String(queryKey[1]), signal),
})
const exam = computed(() => examQuery.data.value)
const hasLocalChanges = computed(() => snapshot(draftQuestions.value) !== savedSnapshot.value)
const pendingCount = computed(() => draftQuestions.value.filter((question) => question.answer_key === null).length)
const isReadOnly = computed(() => exam.value?.status === 'PUBLISHED')

watch(exam, (loadedExam) => {
  if (!loadedExam) return
  if (loadedExam.id !== loadedExamId.value || !hasLocalChanges.value) {
    loadedExamId.value = loadedExam.id
    draftQuestions.value = loadedExam.questions.map((question) => ({ ...question }))
    savedSnapshot.value = snapshot(draftQuestions.value)
  }
}, { immediate: true })

const saveMutation = useMutation({
  mutationFn: ({ targetExamId, questions }: {
    targetExamId: string
    questions: { question_number: number; printed_number: number; options_count: number; answer_key: string | null }[]
  }) => saveAnswerKey(targetExamId, questions),
  onSuccess: (savedExam) => {
    queryClient.setQueryData(['exam', savedExam.id], savedExam)
    if (examId.value !== savedExam.id) return
    draftQuestions.value = savedExam.questions.map((question) => ({ ...question }))
    savedSnapshot.value = snapshot(draftQuestions.value)
    void queryClient.invalidateQueries({ queryKey: ['exams'] })
    liveMessage.value = 'Gabarito salvo.'
  },
})

const publishMutation = useMutation({
  mutationFn: (targetExamId: string) => publishExam(targetExamId),
  onSuccess: (publishedExam) => {
    queryClient.setQueryData(['exam', publishedExam.id], publishedExam)
    if (examId.value !== publishedExam.id) return
    void queryClient.invalidateQueries({ queryKey: ['exams'] })
    liveMessage.value = 'Prova publicada.'
  },
})

const isSaving = computed(() => saveMutation.isPending.value)
const isPublishing = computed(() => publishMutation.isPending.value)
const isBusy = computed(() => isSaving.value || isPublishing.value)
const saveError = computed(() => getErrorMessage(saveMutation.error.value))
const publishError = computed(() => getErrorMessage(publishMutation.error.value))
const loadError = computed(() => getErrorMessage(examQuery.error.value))
const canPublish = computed(() => Boolean(
  exam.value
  && !isReadOnly.value
  && !hasLocalChanges.value
  && pendingCount.value === 0
  && !isBusy.value,
))
const optionCounts = Array.from({ length: 25 }, (_, index) => index + 2)

function getErrorMessage(error: Error | ApiClientError | null | undefined): string {
  if (!error) return ''
  return userFriendlyApiError(error, 'Não foi possível concluir a operação. Confira os dados e tente novamente.')
}

function optionLetters(count: number): string[] {
  return Array.from({ length: count }, (_, index) => String.fromCharCode(65 + index))
}

function updateOptionCount(question: QuestionRead, count: number) {
  question.options_count = count
  question.is_custom_options = count !== (exam.value?.default_options_count ?? count)
  if (question.answer_key && question.answer_key > String.fromCharCode(64 + count)) {
    question.answer_key = null
    liveMessage.value = `A resposta da questão ${question.question_number} foi removida porque a alternativa ficou fora do intervalo.`
  }
}

function resetOptions(question: QuestionRead) {
  updateOptionCount(question, exam.value?.default_options_count ?? question.options_count)
}

function save() {
  if (!isBusy.value && hasLocalChanges.value) {
    saveMutation.mutate({
      targetExamId: examId.value,
      questions: draftQuestions.value.map((question) => ({
        question_number: question.question_number,
        printed_number: question.printed_number,
        options_count: question.options_count,
        answer_key: question.answer_key,
      })),
    })
  }
}

function publish() {
  if (canPublish.value) publishMutation.mutate(examId.value)
}

function retryLoad() {
  void examQuery.refetch()
}
</script>

<template>
  <section class="page-intro">
    <p class="eyebrow">
      Gestão de provas
    </p>
    <h1
      id="page-title"
      tabindex="-1"
    >
      {{ exam?.title ?? 'Gabarito da prova' }}
    </h1>
    <p v-if="exam">
      {{ exam.total_questions }} questões · padrão {{ String.fromCharCode(64 + exam.default_options_count) }} opções
    </p>
  </section>

  <section
    v-if="examQuery.isPending.value"
    class="state-panel"
    aria-busy="true"
  >
    <p>Carregando gabarito</p>
  </section>
  <section
    v-else-if="examQuery.isError.value && !exam"
    class="state-panel"
    role="alert"
  >
    <p>{{ examQuery.error.value?.kind === 'http' && examQuery.error.value.status === 404 ? 'Prova não encontrada.' : loadError }}</p>
    <button
      class="button-primary"
      type="button"
      @click="retryLoad"
    >
      Tentar novamente
    </button>
  </section>
  <section
    v-else-if="exam"
    class="content-section answer-key-section"
    aria-labelledby="answer-key-heading"
  >
    <div class="section-heading">
      <h2 id="answer-key-heading">
        Gabarito
      </h2>
      <span class="muted-copy">{{ pendingCount }} {{ pendingCount === 1 ? 'questão pendente' : 'questões pendentes' }}</span>
    </div>

    <p
      v-if="isReadOnly"
      class="exam-status"
    >
      Publicada
    </p>
    <RouterLink
      v-if="isReadOnly"
      class="button-secondary upload-exam-link"
      :to="{ path: '/upload', query: { examId: exam.id } }"
    >
      Enviar fotos
    </RouterLink>
    <p
      v-else-if="hasLocalChanges"
      class="muted-copy"
    >
      Alterações por salvar
    </p>
    <p
      v-else-if="liveMessage"
      class="muted-copy"
    >
      {{ liveMessage }}
    </p>

    <ol
      class="answer-question-list"
      :aria-busy="examQuery.isFetching.value"
    >
      <li
        v-for="question in draftQuestions"
        :key="question.id"
      >
        <fieldset
          class="answer-question"
          :disabled="isReadOnly || isBusy"
        >
          <legend>Questão {{ question.question_number }}</legend>
          <div class="question-settings">
            <label :for="`printed-${question.question_number}`">Número impresso</label>
            <input
              :id="`printed-${question.question_number}`"
              v-model.number="question.printed_number"
              type="number"
              min="1"
              step="1"
              required
              :aria-label="`Número impresso da questão interna ${question.question_number}`"
            >
            <label :for="`options-${question.question_number}`">Alternativas</label>
            <select
              :id="`options-${question.question_number}`"
              :name="`options-${question.question_number}`"
              :value="question.options_count"
              :aria-label="`Alternativas da questão ${question.question_number}`"
              @change="updateOptionCount(question, Number(($event.target as HTMLSelectElement).value))"
            >
              <option
                v-for="count in optionCounts"
                :key="count"
                :value="count"
              >
                {{ count }}
              </option>
            </select>
            <button
              class="text-button"
              type="button"
              @click="resetOptions(question)"
            >
              Usar padrão da prova
            </button>
            <button
              class="text-button"
              type="button"
              @click="question.answer_key = null"
            >
              Limpar resposta
            </button>
          </div>
          <div
            class="answer-bubbles"
            role="radiogroup"
            :aria-label="`Resposta da questão ${question.question_number}`"
          >
            <label
              v-for="option in optionLetters(question.options_count)"
              :key="option"
              class="answer-bubble"
              :class="{ 'is-selected': question.answer_key === option }"
            >
              <input
                v-model="question.answer_key"
                type="radio"
                :name="`answer-${question.question_number}`"
                :value="option"
                :aria-label="`Questão ${question.question_number}, alternativa ${option}`"
                @change="liveMessage = `Questão ${question.question_number}, alternativa ${option} selecionada.`"
              >
              <span>{{ option }}</span>
            </label>
          </div>
        </fieldset>
      </li>
    </ol>

    <div class="answer-key-actions">
      <button
        class="button-primary save-answer-key"
        type="button"
        :disabled="isReadOnly || isBusy || !hasLocalChanges"
        @click="save"
      >
        {{ isSaving ? 'Salvando gabarito' : 'Salvar gabarito' }}
      </button>
      <button
        class="button-secondary publish-exam"
        type="button"
        :disabled="!canPublish"
        @click="publish"
      >
        {{ isPublishing ? 'Publicando prova' : 'Publicar prova' }}
      </button>
    </div>
    <p
      v-if="saveError"
      role="alert"
      class="form-error"
    >
      {{ saveError }}
    </p>
    <p
      v-if="publishError"
      role="alert"
      class="form-error"
    >
      {{ publishError }}
    </p>
    <p
      class="sr-only"
      role="status"
      aria-live="polite"
    >
      {{ liveMessage }}
    </p>
  </section>
</template>
