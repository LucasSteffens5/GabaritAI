<script setup lang="ts">
import { useQuery } from '@tanstack/vue-query'
import { computed, nextTick, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  fetchExam,
  fetchExamResults,
  fetchExamResultsSummary,
  fetchExams,
  fetchSubmissionResultDetail,
  resolveImageUrl,
  type ApiClientError,
  type ExamDetail,
  type ExamPage,
  type ExamResultsPage,
  type ExamResultsSummary,
  type ResultQuestion,
  type ResultStatus,
  type SubmissionResultDetail,
} from '../api/client'
import {
  detectionFailureMessage,
  qualityFailureGuidance,
  qualityFailureLabel,
  userFriendlyApiError,
} from '../api/error-messages'

const route = useRoute()
const router = useRouter()
const limit = 20
const examId = computed(() => typeof route.query.examId === 'string' ? route.query.examId : '')
const statusFilter = ref<ResultStatus | ''>('')
const searchDraft = ref('')
const searchTerm = ref('')
const offset = ref(0)
const selectedSubmissionId = ref('')
const dialog = ref<HTMLDialogElement | null>(null)
const tableHeading = ref<HTMLElement | null>(null)
const openButton = ref<HTMLElement | null>(null)
const returnFocusAfterClose = ref(true)
const imageFailed = ref(false)
const imageRetryKey = ref(0)

const exams = useQuery<ExamPage, ApiClientError>({
  queryKey: ['results-exams'],
  queryFn: ({ signal }) => fetchExams(100, 0, signal),
})
const publishedExams = computed(() => exams.data.value?.items.filter((exam) => exam.status === 'PUBLISHED') ?? [])
const examQuery = useQuery<ExamDetail, ApiClientError>({
  queryKey: computed(() => ['exam', examId.value]),
  enabled: computed(() => !!examId.value),
  queryFn: ({ queryKey, signal }) => fetchExam(String(queryKey[1]), signal),
})
const isPublishedExam = computed(() => examQuery.data.value?.status === 'PUBLISHED')
const selectedExamUnavailable = computed(() => examQuery.error.value?.kind === 'http'
  && examQuery.error.value.status === 404)
const summary = useQuery<ExamResultsSummary, ApiClientError>({
  queryKey: computed(() => ['exam-results-summary', examId.value]),
  enabled: computed(() => isPublishedExam.value),
  queryFn: ({ queryKey, signal }) => fetchExamResultsSummary(String(queryKey[1]), signal),
})
const results = useQuery<ExamResultsPage, ApiClientError>({
  queryKey: computed(() => ['exam-results', examId.value, {
    limit,
    offset: offset.value,
    status: statusFilter.value || undefined,
    q: searchTerm.value || undefined,
  }]),
  enabled: computed(() => isPublishedExam.value),
  queryFn: ({ queryKey, signal }) => {
    const filters = queryKey[2] as { limit: number; offset: number; status?: ResultStatus; q?: string }
    return fetchExamResults(String(queryKey[1]), filters, signal)
  },
})
const detail = useQuery<SubmissionResultDetail, ApiClientError>({
  queryKey: computed(() => ['submission-result-detail', selectedSubmissionId.value]),
  enabled: computed(() => !!selectedSubmissionId.value),
  queryFn: ({ queryKey, signal }) => fetchSubmissionResultDetail(String(queryKey[1]), signal),
})
const currentPage = computed(() => results.data.value)
const hasPrevious = computed(() => offset.value > 0)
const hasNext = computed(() => (currentPage.value?.total ?? 0) > offset.value + limit)
const pageNumber = computed(() => Math.floor(offset.value / limit) + 1)
const pageCount = computed(() => Math.max(1, Math.ceil((currentPage.value?.total ?? 0) / limit)))
const detailData = computed(() => detail.data.value)
const detailImageUrl = computed(() => detailData.value ? resolveImageUrl(detailData.value.image_url) : '')

watch(examId, () => {
  offset.value = 0
  statusFilter.value = ''
  searchDraft.value = ''
  searchTerm.value = ''
  returnFocusAfterClose.value = false
  selectedSubmissionId.value = ''
  if (dialog.value?.open) dialog.value.close()
  imageFailed.value = false
  imageRetryKey.value = 0
})

function selectExam(value: string) {
  void router.replace({ query: { ...route.query, examId: value || undefined } })
}

function applySearch() {
  const nextTerm = searchDraft.value.trim()
  if (nextTerm === searchTerm.value) return
  offset.value = 0
  searchTerm.value = nextTerm
}

function updateStatus(value: string) {
  statusFilter.value = value as ResultStatus | ''
  offset.value = 0
}

function formatGrade(value: number | null): string {
  if (value === null) return 'Sem notas'
  return new Intl.NumberFormat('pt-BR', { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(value)
}

function formatPercent(value: number | null): string {
  if (value === null) return '—'
  return `${new Intl.NumberFormat('pt-BR', { maximumFractionDigits: 2 }).format(value)}%`
}

function statusLabel(status: ResultStatus): string {
  const labels: Record<ResultStatus, string> = {
    GRADED: 'Corrigida',
    NEEDS_REVIEW: 'Em revisão',
    REJECTED: 'Foto reprovada',
  }
  return labels[status]
}

function errorMessage(error: ApiClientError | null, fallback: string): string {
  return userFriendlyApiError(error, fallback)
}

async function openDetail(submissionId: string, event: MouseEvent) {
  openButton.value = event.currentTarget instanceof HTMLElement ? event.currentTarget : null
  returnFocusAfterClose.value = true
  selectedSubmissionId.value = submissionId
  imageFailed.value = false
  imageRetryKey.value = 0
  await nextTick()
  if (!dialog.value?.open) dialog.value?.showModal()
  await nextTick()
  dialog.value?.querySelector<HTMLElement>('.result-dialog-close')?.focus()
}

function closeDetail() {
  selectedSubmissionId.value = ''
  imageFailed.value = false
  if (!returnFocusAfterClose.value) return
  void nextTick(() => {
    if (openButton.value?.isConnected && !openButton.value.hasAttribute('disabled')) {
      openButton.value.focus()
      return
    }
    tableHeading.value?.focus()
  })
}

function retryImage() {
  imageFailed.value = false
  imageRetryKey.value += 1
}

function optionLabel(option: string | null): string {
  if (option === null) return 'Sem leitura'
  if (option === 'BLANK') return 'Em branco'
  if (option === 'ANNULLED') return 'Anulada'
  return option
}

function questionStatus(question: ResultQuestion): string {
  if (question.is_correct === true) return 'Acerto'
  if (question.is_correct === false) return 'Erro'
  if (question.manual_override === null) return 'Aguardando revisão'
  return 'Sem leitura'
}

function modelVersionLabel(modelVersion: string): string {
  return modelVersion.split(':').map((digest) => digest.slice(0, 12)).join(' · ')
}

function retrySummary() {
  void summary.refetch()
}

function retryResults() {
  void results.refetch()
}
</script>

<template>
  <section class="page-intro results-page-intro">
    <p class="eyebrow">
      Correção de provas
    </p>
    <h1
      id="page-title"
      tabindex="-1"
    >
      Resultados
    </h1>
    <p>Consulte o desempenho da turma e confira cada resposta corrigida.</p>
  </section>

  <section
    class="content-section results-selection"
    aria-labelledby="results-selection-heading"
  >
    <h2
      id="results-selection-heading"
      class="sr-only"
    >
      Selecionar prova
    </h2>
    <div class="form-field">
      <label for="results-exam">Prova publicada</label>
      <select
        id="results-exam"
        :value="examId"
        @change="selectExam(($event.target as HTMLSelectElement).value)"
      >
        <option value="">
          Selecione uma prova
        </option>
        <option
          v-for="item in publishedExams"
          :key="item.id"
          :value="item.id"
        >
          {{ item.title }}
        </option>
      </select>
    </div>

    <div
      v-if="exams.isPending.value"
      class="state-panel"
      aria-busy="true"
    >
      <p>Carregando provas…</p>
    </div>
    <div
      v-else-if="exams.isError.value && !exams.data.value"
      class="state-panel"
      role="alert"
    >
      <p>{{ errorMessage(exams.error.value, 'Não foi possível carregar as provas.') }}</p>
      <button
        class="button-primary"
        type="button"
        @click="exams.refetch()"
      >
        Tentar novamente
      </button>
    </div>
    <p
      v-else-if="publishedExams.length === 0"
      class="muted-copy"
    >
      Não há provas publicadas disponíveis.
    </p>
    <p
      v-else-if="!examId"
      class="muted-copy"
    >
      Selecione uma prova para consultar os resultados.
    </p>
    <div
      v-else-if="examQuery.isPending.value"
      class="state-panel"
      aria-busy="true"
    >
      <p>Carregando prova…</p>
    </div>
    <div
      v-else-if="selectedExamUnavailable || (examQuery.data.value && !isPublishedExam)"
      class="state-panel"
      role="alert"
    >
      <p>Esta prova não está disponível para consulta de resultados.</p>
      <button
        class="button-primary"
        type="button"
        @click="examQuery.refetch()"
      >
        Tentar novamente
      </button>
    </div>
    <div
      v-else-if="examQuery.isError.value"
      class="state-panel"
      role="alert"
    >
      <p>{{ errorMessage(examQuery.error.value, 'Não foi possível carregar a prova.') }}</p>
      <button
        class="button-primary"
        type="button"
        @click="examQuery.refetch()"
      >
        Tentar novamente
      </button>
    </div>
  </section>

  <template v-if="isPublishedExam">
    <section
      class="content-section results-summary"
      aria-labelledby="summary-heading"
    >
      <div class="section-heading">
        <h2 id="summary-heading">
          Resumo da turma
        </h2>
        <span
          v-if="summary.isFetching.value"
          class="muted-copy"
          role="status"
        >Atualizando…</span>
      </div>
      <div
        v-if="summary.isPending.value"
        class="state-panel"
        aria-busy="true"
      >
        <p>Carregando resumo…</p>
      </div>
      <div
        v-else-if="summary.isError.value && !summary.data.value"
        class="state-panel"
        role="alert"
      >
        <p>{{ errorMessage(summary.error.value, 'Não foi possível carregar o resumo.') }}</p>
        <button
          class="button-primary"
          type="button"
          @click="retrySummary"
        >
          Tentar novamente
        </button>
      </div>
      <template v-else-if="summary.data.value">
        <dl class="result-metrics">
          <div><dt>Submissões recebidas</dt><dd>{{ summary.data.value.total_submissions }}</dd></div>
          <div><dt>Corrigidas</dt><dd>{{ summary.data.value.graded_count }}</dd></div>
          <div><dt>Média da turma</dt><dd>{{ formatGrade(summary.data.value.average_grade) }}</dd></div>
          <div><dt>Maior nota</dt><dd>{{ formatGrade(summary.data.value.highest_grade) }}</dd></div>
          <div><dt>Menor nota</dt><dd>{{ formatGrade(summary.data.value.lowest_grade) }}</dd></div>
          <div><dt>Fotos reprovadas</dt><dd>{{ summary.data.value.rejected_count }}</dd></div>
          <div><dt>Pendentes de revisão</dt><dd>{{ summary.data.value.needs_review_count }}</dd></div>
        </dl>
        <p class="muted-copy result-note">
          O total inclui submissões que aguardam processamento. Elas ainda não aparecem na tabela.
        </p>
      </template>
    </section>

    <section
      class="content-section results-list"
      aria-labelledby="results-table-heading"
    >
      <div class="section-heading results-table-heading">
        <h2
          id="results-table-heading"
          ref="tableHeading"
          tabindex="-1"
        >
          Resultados por aluno
        </h2>
        <span
          v-if="currentPage"
          class="muted-copy"
        >{{ currentPage.total }} submissões</span>
      </div>
      <form
        class="result-filters"
        @submit.prevent="applySearch"
      >
        <label
          class="form-field result-search"
          for="student-search"
        >
          Buscar aluno
          <input
            id="student-search"
            v-model="searchDraft"
            type="search"
            maxlength="200"
            placeholder="Nome ou identificador"
          >
        </label>
        <label
          class="form-field result-status-filter"
          for="status-filter"
        >
          Status
          <select
            id="status-filter"
            :value="statusFilter"
            aria-label="Filtrar por status"
            @change="updateStatus(($event.target as HTMLSelectElement).value)"
          >
            <option value="">Todos</option>
            <option value="GRADED">Corrigida</option>
            <option value="NEEDS_REVIEW">Em revisão</option>
            <option value="REJECTED">Foto reprovada</option>
          </select>
        </label>
        <button
          class="button-primary result-search-button"
          type="submit"
        >
          Buscar
        </button>
      </form>

      <div
        v-if="results.isPending.value"
        class="state-panel"
        aria-busy="true"
      >
        <p>Carregando resultados…</p>
      </div>
      <div
        v-else-if="results.isError.value && !currentPage"
        class="state-panel"
        role="alert"
      >
        <p>{{ errorMessage(results.error.value, 'Não foi possível carregar os resultados.') }}</p>
        <button
          class="button-primary"
          type="button"
          @click="retryResults"
        >
          Tentar novamente
        </button>
      </div>
      <div
        v-else-if="currentPage && currentPage.total === 0 && !statusFilter && !searchTerm"
        class="state-panel"
      >
        <p>Nenhum resultado disponível para esta prova.</p>
      </div>
      <div
        v-else-if="currentPage && currentPage.total === 0"
        class="state-panel"
      >
        <p>Nenhuma submissão corresponde aos filtros.</p>
      </div>
      <template v-else-if="currentPage">
        <p
          v-if="results.isError.value"
          class="refresh-error"
          role="status"
        >
          Não foi possível atualizar a lista. <button
            class="text-button"
            type="button"
            @click="retryResults"
          >
            Tentar novamente
          </button>
        </p>
        <div
          class="results-table-wrap"
          :aria-busy="results.isFetching.value"
        >
          <table class="results-table">
            <thead>
              <tr>
                <th scope="col">
                  Aluno
                </th><th scope="col">
                  Acertos
                </th><th scope="col">
                  Percentual
                </th><th scope="col">
                  Nota
                </th><th scope="col">
                  Status
                </th><th scope="col">
                  <span class="sr-only">Ações</span>
                </th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="item in currentPage.items"
                :key="item.id"
                :class="`result-row status-${item.status.toLowerCase()}`"
              >
                <th
                  scope="row"
                  data-label="Aluno"
                >
                  {{ item.student_identifier }}
                </th>
                <td data-label="Acertos">
                  {{ item.correct_count === null ? '—' : `${item.correct_count}/${item.total_questions}` }}
                </td>
                <td data-label="Percentual">
                  {{ formatPercent(item.percentage) }}
                </td>
                <td data-label="Nota">
                  {{ item.final_grade === null ? '—' : formatGrade(item.final_grade) }}
                </td>
                <td data-label="Status">
                  <span
                    class="result-status-badge"
                    :class="`badge-${item.status.toLowerCase()}`"
                  >{{ statusLabel(item.status) }}</span>
                </td>
                <td data-label="Ações">
                  <button
                    class="button-secondary result-detail-button"
                    type="button"
                    :aria-label="`Ver espelho de ${item.student_identifier}`"
                    @click="openDetail(item.id, $event)"
                  >
                    Ver espelho
                  </button>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <nav
          class="pagination"
          aria-label="Paginação dos resultados"
        >
          <button
            class="button-secondary"
            type="button"
            :disabled="!hasPrevious || results.isFetching.value"
            @click="offset = Math.max(0, offset - limit)"
          >
            Página anterior
          </button>
          <span aria-live="polite">Página {{ pageNumber }} de {{ pageCount }}</span>
          <button
            class="button-secondary"
            type="button"
            :disabled="!hasNext || results.isFetching.value"
            @click="offset += limit"
          >
            Próxima página
          </button>
        </nav>
      </template>
    </section>
  </template>

  <dialog
    ref="dialog"
    class="result-dialog"
    aria-labelledby="result-dialog-title"
    @close="closeDetail"
  >
    <div class="dialog-heading">
      <div>
        <p class="eyebrow">
          Espelho de correção
        </p>
        <h2 id="result-dialog-title">
          {{ detailData?.student_identifier ?? 'Resultado do aluno' }}
        </h2>
      </div>
      <button
        class="button-icon-close result-dialog-close"
        type="button"
        aria-label="Fechar espelho"
        @click="dialog?.close()"
      >
        ×
      </button>
    </div>
    <div
      v-if="detail.isPending.value"
      class="state-panel"
      aria-busy="true"
    >
      <p>Carregando espelho…</p>
    </div>
    <div
      v-else-if="detail.isError.value && !detailData"
      class="state-panel"
      role="alert"
    >
      <p>{{ errorMessage(detail.error.value, 'Não foi possível carregar o espelho.') }}</p>
      <button
        class="button-primary"
        type="button"
        @click="detail.refetch()"
      >
        Tentar novamente
      </button>
    </div>
    <template v-else-if="detailData">
      <p class="result-detail-summary">
        {{ statusLabel(detailData.status) }}<span aria-hidden="true"> · </span>
        {{ detailData.correct_count === null ? 'Pontuação indisponível' : `${detailData.correct_count}/${detailData.total_questions} acertos` }}<span aria-hidden="true"> · </span>
        {{ detailData.final_grade === null ? 'Nota indisponível' : `Nota ${formatGrade(detailData.final_grade)}` }}
      </p>
      <p
        v-if="detail.isError.value"
        class="refresh-error"
        role="status"
      >
        Não foi possível atualizar o espelho. <button
          class="text-button"
          type="button"
          @click="detail.refetch()"
        >
          Tentar novamente
        </button>
      </p>
      <ul
        v-if="detailData.quality_gate_status === 'REJECTED'"
        class="quality-reasons"
        aria-label="Motivos da reprovação da foto"
      >
        <li
          v-for="reason in detailData.quality_failure_reasons"
          :key="reason"
        >
          {{ qualityFailureLabel(reason) }}
        </li>
      </ul>
      <p
        v-if="detailData.quality_gate_status === 'REJECTED'"
        class="muted-copy quality-guidance"
      >
        {{ qualityFailureGuidance(detailData.quality_failure_reasons) }}
      </p>
      <div class="result-detail-layout">
        <section
          class="result-photo-panel"
          aria-label="Foto da prova"
        >
          <div
            v-if="imageFailed"
            class="state-panel"
            role="status"
          >
            <p>Não foi possível carregar a foto da prova.</p>
            <button
              class="button-secondary"
              type="button"
              @click="retryImage"
            >
              Tentar carregar foto novamente
            </button>
          </div>
          <img
            v-else
            :key="imageRetryKey"
            class="result-photo"
            :src="detailImageUrl"
            :alt="`Foto da prova de ${detailData.student_identifier}`"
            @error="imageFailed = true"
          >
        </section>
        <ol class="result-question-list">
          <li
            v-for="question in detailData.questions"
            :key="question.question_number"
            class="result-question-card"
            :class="`question-${question.is_correct === true ? 'correct' : question.is_correct === false ? 'incorrect' : 'pending'}`"
          >
            <div class="result-question-heading">
              <h3>Questão {{ question.question_number }}</h3>
              <span
                class="question-result-label"
                :class="`label-${question.is_correct === true ? 'correct' : question.is_correct === false ? 'incorrect' : 'pending'}`"
              >{{ questionStatus(question) }}</span>
            </div>
            <p><strong>Resposta lida:</strong> {{ optionLabel(question.read_option) }}</p>
            <p><strong>Resposta considerada:</strong> {{ optionLabel(question.effective_option) }}</p>
            <p><strong>Gabarito:</strong> {{ question.correct_option ?? '—' }}</p>
            <p v-if="question.uncertainty_reason">
              <strong>Motivo da revisão:</strong> {{ detectionFailureMessage(question.uncertainty_reason) }}
            </p>
            <p
              v-if="question.model_version"
              :title="question.model_version"
            >
              <strong>Pesos usados:</strong> {{ modelVersionLabel(question.model_version) }}
            </p>
            <p
              v-if="question.ocr_model_version"
              :title="question.ocr_model_version"
            >
              <strong>OCR usado:</strong> {{ question.ocr_model_version }}
            </p>
            <span
              v-if="question.manual_override !== null"
              class="manual-review-badge"
            >Revisada manualmente</span>
          </li>
        </ol>
      </div>
    </template>
  </dialog>
</template>
