<script setup lang="ts">
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { computed, nextTick, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  fetchExam,
  fetchExams,
  fetchReviewQueue,
  linkQuestionToRegion,
  resolveAnswer,
  resolveImageUrl,
  type ApiClientError,
  type ExamDetail,
  type ExamPage,
  type ManualDecision,
  type DetectedQuestionRegion,
  type ReviewQueue,
  type SubmissionDetail,
} from '../api/client'
import { detectionFailureMessage, userFriendlyApiError } from '../api/error-messages'

const route = useRoute()
const router = useRouter()
const queryClient = useQueryClient()
const examId = computed(() => typeof route.query.examId === 'string' ? route.query.examId : '')
const selectedSubmissionId = ref('')
const selectedQuestionNumber = ref<number | null>(null)
const imageLoaded = ref(false)
const imageFailed = ref(false)
const imageRetryKey = ref(0)
const scale = ref(1)
const panX = ref(0)
const panY = ref(0)
const dragStart = ref<{ x: number; y: number; panX: number; panY: number } | null>(null)
const viewport = ref<HTMLElement | null>(null)
const reviewImage = ref<HTMLImageElement | null>(null)
const questionHeading = ref<HTMLElement | null>(null)
const completionHeading = ref<HTMLElement | null>(null)
const liveMessage = ref('')
const saveError = ref('')
const retryDecision = ref<ManualDecision | null>(null)
const refreshFailed = ref(false)

const exams = useQuery<ExamPage, ApiClientError>({
  queryKey: ['review-exams'],
  queryFn: ({ signal }) => fetchExams(100, 0, signal),
})
const publishedExams = computed(() => exams.data.value?.items.filter((exam) => exam.status === 'PUBLISHED') ?? [])
const exam = useQuery<ExamDetail, ApiClientError>({
  queryKey: computed(() => ['exam', examId.value]),
  enabled: computed(() => !!examId.value),
  queryFn: ({ queryKey, signal }) => fetchExam(String(queryKey[1]), signal),
})
const queueKey = computed(() => ['review-queue', examId.value] as const)
const queue = useQuery<ReviewQueue, ApiClientError>({
  queryKey: queueKey,
  enabled: computed(() => !!examId.value),
  queryFn: ({ queryKey, signal }) => fetchReviewQueue(String(queryKey[1]), signal),
})
const groups = computed(() => queue.data.value?.items ?? [])
const currentGroup = computed(() =>
  groups.value.find((group) => group.submission_id === selectedSubmissionId.value) ?? groups.value[0],
)
const currentQuestion = computed(() => {
  if (!currentGroup.value) return undefined
  return currentGroup.value.questions.find(
    (question) => question.question_number === selectedQuestionNumber.value,
  ) ?? currentGroup.value.questions[0]
})
const selectedExamUnavailable = computed(() => exam.error.value?.kind === 'http'
  && exam.error.value.status === 404)
const imageStyle = computed(() => ({
  transform: `translate(${panX.value}px, ${panY.value}px) scale(${scale.value})`,
}))
const canResolveCurrentQuestion = computed(() => Boolean(
  currentGroup.value?.coverage_complete && currentQuestion.value?.question_located,
))
const canCorrectQuestionLink = computed(() => Boolean(
  currentGroup.value
  && currentQuestion.value
  && (!currentQuestion.value.question_located
    || currentQuestion.value.detected_printed_number !== currentQuestion.value.printed_number)
  && (currentGroup.value.question_regions?.length ?? 0) > 0,
))

watch(examId, () => {
  selectedSubmissionId.value = ''
  selectedQuestionNumber.value = null
  scale.value = 1
  panX.value = 0
  panY.value = 0
  imageLoaded.value = false
  imageFailed.value = false
  saveError.value = ''
  retryDecision.value = null
  liveMessage.value = ''
  refreshFailed.value = false
})

watch(currentGroup, (group, previous) => {
  if (group?.submission_id === previous?.submission_id) return
  selectedSubmissionId.value = group?.submission_id ?? ''
  selectedQuestionNumber.value = group?.questions[0]?.question_number ?? null
  scale.value = 1
  panX.value = 0
  panY.value = 0
  imageLoaded.value = false
  imageFailed.value = false
}, { immediate: true })

watch(currentQuestion, async (question) => {
  if (!question) {
    if (queue.data.value?.pending_question_count === 0) {
      await nextTick()
      completionHeading.value?.focus()
    }
    return
  }
  selectedQuestionNumber.value = question.question_number
  await nextTick()
  questionHeading.value?.focus()
})

const resolveMutation = useMutation<SubmissionDetail, ApiClientError, {
  targetExamId: string
  submissionId: string
  questionNumber: number
  decision: ManualDecision
}>({
  mutationFn: ({ submissionId, questionNumber, decision }) =>
    resolveAnswer(submissionId, questionNumber, decision),
  onMutate: ({ decision }) => {
    retryDecision.value = decision
    saveError.value = ''
  },
  onSuccess: async (_, variables) => {
    retryDecision.value = null
    if (examId.value !== variables.targetExamId) return
    try {
      const latest: ReviewQueue = await fetchReviewQueue(variables.targetExamId)
      queryClient.setQueryData(queueKey.value, latest)
      const sameSubmission = latest.items.find(
        (item) => item.submission_id === variables.submissionId,
      )
      const nextGroup = sameSubmission ?? latest.items[0]
      selectedSubmissionId.value = nextGroup?.submission_id ?? ''
      selectedQuestionNumber.value = nextGroup?.questions[0]?.question_number ?? null
      refreshFailed.value = false
      liveMessage.value = latest.pending_question_count === 0
        ? 'A fila de revisão foi concluída.'
        : `Decisão salva. ${latest.pending_question_count} questões continuam aguardando revisão.`
    } catch {
      refreshFailed.value = true
      liveMessage.value = 'Decisão salva. Atualize a fila para continuar.'
    }
  },
  onError: async (error: ApiClientError, variables) => {
    if (examId.value !== variables.targetExamId) return
    if (error.kind === 'http' && error.status === 409) {
      saveError.value = ''
      liveMessage.value = 'Esta resposta mudou. A fila foi atualizada.'
      try {
        const latest = await fetchReviewQueue(variables.targetExamId)
        queryClient.setQueryData(queueKey.value, latest)
        if (!latest.items.some((item) => item.submission_id === selectedSubmissionId.value
          && item.questions.some((question) => question.question_number === selectedQuestionNumber.value))) {
          selectedSubmissionId.value = latest.items[0]?.submission_id ?? ''
          selectedQuestionNumber.value = latest.items[0]?.questions[0]?.question_number ?? null
        }
      } catch {
        refreshFailed.value = true
      }
      retryDecision.value = null
      return
    }
    saveError.value = userFriendlyApiError(error, 'Não foi possível salvar a resposta. Confira os dados e tente novamente.')
  },
})

const linkMutation = useMutation<SubmissionDetail, ApiClientError, {
  targetExamId: string
  submissionId: string
  questionNumber: number
  region: DetectedQuestionRegion
  imageRevision: number
}>({
  mutationFn: ({ submissionId, questionNumber, region, imageRevision }) =>
    linkQuestionToRegion(submissionId, questionNumber, {
      region_id: region.id,
      expected_image_revision: imageRevision,
    }),
  onMutate: () => {
    saveError.value = ''
  },
  onSuccess: async (_, variables) => {
    if (examId.value !== variables.targetExamId) return
    try {
      const latest = await fetchReviewQueue(variables.targetExamId)
      queryClient.setQueryData(queueKey.value, latest)
      selectedSubmissionId.value = variables.submissionId
      selectedQuestionNumber.value = variables.questionNumber
      liveMessage.value = 'Região vinculada. Confira a marca e confirme a resposta.'
      refreshFailed.value = false
    } catch {
      refreshFailed.value = true
      liveMessage.value = 'Região vinculada. Atualize a fila para continuar.'
    }
  },
  onError: async (error, variables) => {
    if (examId.value !== variables.targetExamId) return
    saveError.value = userFriendlyApiError(
      error,
      'Não foi possível vincular a questão. Atualize a fila e tente novamente.',
    )
    if (error.kind === 'http' && error.status === 409) {
      try {
        const latest = await fetchReviewQueue(variables.targetExamId)
        queryClient.setQueryData(queueKey.value, latest)
      } catch {
        refreshFailed.value = true
      }
    }
  },
})

function selectExam(event: Event) {
  const id = (event.target as HTMLSelectElement).value
  void router.replace({ query: id ? { examId: id } : {} })
}

function chooseDecision(decision: ManualDecision) {
  if (!currentGroup.value || !currentQuestion.value || !imageLoaded.value
    || resolveMutation.isPending.value || linkMutation.isPending.value) return
  resolveMutation.mutate({
    targetExamId: examId.value,
    submissionId: currentGroup.value.submission_id,
    questionNumber: currentQuestion.value.question_number,
    decision,
  })
}

function chooseQuestionRegion(region: DetectedQuestionRegion) {
  if (!currentGroup.value || !currentQuestion.value || !imageLoaded.value
    || linkMutation.isPending.value) return
  linkMutation.mutate({
    targetExamId: examId.value,
    submissionId: currentGroup.value.submission_id,
    questionNumber: currentQuestion.value.question_number,
    region,
    imageRevision: currentGroup.value.image_revision,
  })
}

function retrySave() {
  if (retryDecision.value) chooseDecision(retryDecision.value)
}

function imageErrorMessage(error: ApiClientError | null): string {
  return userFriendlyApiError(error, 'Não foi possível carregar a prova. Tente novamente.')
}

function ocrLabel(version: string): string {
  return version.toLowerCase().includes('ocrv5')
    ? 'PaddleOCR v5 (CPU)'
    : 'Leitor OCR executado na CPU'
}

function setScale(nextScale: number) {
  scale.value = Math.min(4, Math.max(1, nextScale))
  if (scale.value === 1) {
    panX.value = 0
    panY.value = 0
  } else {
    constrainPan()
  }
}

function jumpToQuestionRegion() {
  const bounds = currentQuestion.value?.question_region
  if (bounds) jumpToBounds(bounds)
}

function jumpToCandidateRegion(region: DetectedQuestionRegion) {
  jumpToBounds(region.region)
}

function jumpToBounds(bounds: number[]) {
  const element = viewport.value
  const image = reviewImage.value
  if (!bounds || bounds.length !== 4 || !element || !image || !imageLoaded.value) return
  setScale(2.5)
  const centerX = ((bounds[0] + bounds[2]) / 2) * image.clientWidth
  const centerY = ((bounds[1] + bounds[3]) / 2) * image.clientHeight
  panX.value = (image.clientWidth / 2 - centerX) * scale.value
  panY.value = (image.clientHeight / 2 - centerY) * scale.value
  constrainPan()
}

function constrainPan() {
  const element = viewport.value
  const image = reviewImage.value
  if (!element || !image) return
  const maxX = Math.max(0, (image.clientWidth * scale.value - element.clientWidth) / 2)
  const maxY = Math.max(0, (image.clientHeight * scale.value - element.clientHeight) / 2)
  panX.value = Math.min(maxX, Math.max(-maxX, panX.value))
  panY.value = Math.min(maxY, Math.max(-maxY, panY.value))
}

function startPan(event: PointerEvent) {
  if (scale.value === 1 || event.button !== 0) return
  dragStart.value = { x: event.clientX, y: event.clientY, panX: panX.value, panY: panY.value }
  ;(event.currentTarget as HTMLElement).setPointerCapture(event.pointerId)
}

function movePan(event: PointerEvent) {
  if (!dragStart.value) return
  panX.value = dragStart.value.panX + event.clientX - dragStart.value.x
  panY.value = dragStart.value.panY + event.clientY - dragStart.value.y
  constrainPan()
}

function stopPan() {
  dragStart.value = null
}

function onViewerKeydown(event: KeyboardEvent) {
  const distance = 32
  const directions: Record<string, [number, number]> = {
    ArrowLeft: [distance, 0],
    ArrowRight: [-distance, 0],
    ArrowUp: [0, distance],
    ArrowDown: [0, -distance],
  }
  const direction = directions[event.key]
  if (!direction || scale.value === 1) return
  event.preventDefault()
  panX.value += direction[0]
  panY.value += direction[1]
  constrainPan()
}

function retryQueue() {
  refreshFailed.value = false
  void queue.refetch()
}

function retryImage() {
  imageFailed.value = false
  imageLoaded.value = false
  imageRetryKey.value += 1
}
</script>

<template>
  <section class="page-intro">
    <h1
      id="page-title"
      tabindex="-1"
    >
      Revisão Manual
    </h1>
    <p>Confira as marcações incertas usando a folha de resposta e o gabarito exibidos.</p>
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
          v-for="item in publishedExams"
          :key="item.id"
          :value="item.id"
        >
          {{ item.title }}
        </option>
        <option
          v-if="examId && !publishedExams.some(({ id }) => id === examId)"
          :value="examId"
        >
          Prova selecionada
        </option>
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
      <p>Não foi possível carregar as provas.</p>
      <button
        class="button-secondary"
        type="button"
        @click="exams.refetch()"
      >
        Tentar novamente
      </button>
    </div>
    <p v-else-if="!publishedExams.length">
      Nenhuma prova publicada.
    </p>
  </section>

  <p
    v-if="!examId"
    class="content-section state-panel"
  >
    Selecione uma prova para revisar as pendências.
  </p>
  <p
    v-else-if="exam.isPending.value"
    role="status"
  >
    Consultando a prova…
  </p>
  <div
    v-else-if="selectedExamUnavailable || exam.data.value?.status === 'DRAFT'"
    role="alert"
  >
    A prova selecionada não está publicada ou não existe.
  </div>
  <div
    v-else-if="exam.isError.value"
    role="alert"
    class="content-section state-panel"
  >
    <p>{{ imageErrorMessage(exam.error.value) }}</p>
    <button
      class="button-secondary"
      type="button"
      @click="exam.refetch()"
    >
      Tentar novamente
    </button>
  </div>
  <p
    v-else-if="queue.isPending.value"
    role="status"
  >
    Carregando a fila de revisão…
  </p>
  <div
    v-else-if="queue.isError.value"
    role="alert"
    class="content-section state-panel"
  >
    <p>Não foi possível carregar a fila de revisão.</p>
    <button
      class="button-secondary"
      type="button"
      @click="queue.refetch()"
    >
      Tentar novamente
    </button>
  </div>
  <section
    v-else-if="queue.data.value"
    class="review-workspace"
    aria-label="Questão para revisar"
  >
    <div
      class="review-progress"
      role="status"
      aria-live="polite"
    >
      {{ queue.data.value.pending_submission_count }} folhas de resposta ·
      {{ queue.data.value.pending_question_count }} questões pendentes
    </div>

    <div
      v-if="refreshFailed"
      class="content-section refresh-error"
      role="alert"
    >
      <p>{{ liveMessage }}</p>
      <button
        type="button"
        class="button-secondary"
        @click="retryQueue"
      >
        Atualizar fila
      </button>
    </div>

    <div
      v-else-if="currentGroup && currentQuestion"
      class="review-split"
    >
      <section
        class="review-photo content-section"
        aria-label="Foto da prova"
      >
        <div
          class="viewer-controls"
          aria-label="Controles da foto"
        >
          <button
            type="button"
            class="button-secondary"
            aria-label="Reduzir zoom"
            :disabled="scale <= 1"
            @click="setScale(scale - 0.5)"
          >
            −
          </button>
          <span aria-live="polite">{{ Math.round(scale * 100) }}%</span>
          <button
            type="button"
            class="button-secondary"
            aria-label="Ampliar foto"
            :disabled="scale >= 4"
            @click="setScale(scale + 0.5)"
          >
            +
          </button>
          <button
            type="button"
            class="button-secondary"
            aria-label="Ajustar foto inteira"
            :disabled="scale === 1"
            @click="setScale(1)"
          >
            Ajustar foto inteira
          </button>
          <button
            v-if="currentQuestion.question_region"
            type="button"
            class="button-secondary"
            :disabled="!imageLoaded"
            @click="jumpToQuestionRegion"
          >
            Ir para questão na foto
          </button>
        </div>
        <div
          ref="viewport"
          class="review-image-viewport"
          :class="{ 'is-zoomed': scale > 1 }"
          tabindex="0"
          aria-label="Foto. Use as setas para deslocar quando ampliada, ou arraste com o ponteiro."
          @keydown="onViewerKeydown"
          @pointerdown="startPan"
          @pointermove="movePan"
          @pointerup="stopPan"
          @pointercancel="stopPan"
        >
          <img
            ref="reviewImage"
            :key="`${currentGroup.submission_id}-${imageRetryKey}`"
            :src="resolveImageUrl(currentGroup.image_url)"
            :alt="`Foto da prova de ${currentGroup.student_identifier}`"
            :style="imageStyle"
            @load="imageLoaded = true; imageFailed = false; constrainPan()"
            @error="imageFailed = true; imageLoaded = false"
          >
          <p
            v-if="!imageLoaded && !imageFailed"
            class="viewer-status"
            role="status"
          >
            Carregando imagem…
          </p>
          <div
            v-if="imageFailed"
            class="viewer-status"
            role="alert"
          >
            <p>Não foi possível carregar a foto.</p>
            <button
              type="button"
              class="button-secondary"
              @click="retryImage"
            >
              Tentar novamente
            </button>
          </div>
        </div>
      </section>

      <section
        class="review-answer content-section"
        aria-labelledby="review-question-heading"
      >
        <p class="student-identifier">
          {{ currentGroup.student_identifier }}
        </p>
        <h2
          id="review-question-heading"
          ref="questionHeading"
          tabindex="-1"
        >
          Questão {{ currentQuestion.question_number }}
        </h2>
        <p class="printed-question-number">
          Número impresso: {{ currentQuestion.printed_number }}
        </p>
        <div
          v-if="!currentGroup.coverage_complete"
          class="review-detection-state is-failed"
          role="alert"
        >
          <strong>Esta folha não mostra todas as questões.</strong>
          <p>
            Questões não localizadas:
            {{ currentGroup.missing_printed_numbers?.join(', ') || 'numeração pendente' }}.
            Substitua a foto completa na área de envio antes de confirmar respostas.
          </p>
        </div>
        <p
          v-else-if="!currentQuestion.question_located"
          class="review-detection-state is-failed"
          role="alert"
        >
          Não encontramos a região desta questão na foto. Substitua a imagem ou confira o enquadramento.
        </p>
        <section
          v-if="canCorrectQuestionLink"
          class="question-region-linker"
          aria-labelledby="question-region-link-heading"
        >
          <h3 id="question-region-link-heading">
            Confira a região desta questão
          </h3>
          <p>
            Selecione a área que corresponde ao número impresso {{ currentQuestion.printed_number }}.
          </p>
          <ul>
            <li
              v-for="(region, index) in currentGroup.question_regions"
              :key="region.id"
            >
              <span>
                Região {{ index + 1 }} ·
                {{ region.detected_printed_number === null ? 'número não identificado' : `número lido ${region.detected_printed_number}` }}
              </span>
              <div class="question-region-actions">
                <button
                  type="button"
                  class="button-secondary"
                  :disabled="!imageLoaded"
                  @click="jumpToCandidateRegion(region)"
                >
                  Ver região na foto
                </button>
                <button
                  type="button"
                  class="button-primary"
                  :disabled="!imageLoaded || linkMutation.isPending.value"
                  @click="chooseQuestionRegion(region)"
                >
                  Vincular à questão {{ currentQuestion.printed_number }}
                </button>
              </div>
            </li>
          </ul>
        </section>
        <div
          class="review-detection-state"
          :class="currentQuestion.read_option === null ? 'is-failed' : 'has-suggestion'"
          role="status"
          aria-live="polite"
        >
          <strong>{{ currentQuestion.read_option === null ? 'Detecção automática falhou' : 'Sugestão automática pendente de confirmação' }}</strong>
          <p v-if="currentQuestion.read_option === null">
            Nenhuma alternativa foi identificada com segurança. Confira a foto e selecione a resposta.
          </p>
          <p v-else>
            O sistema sugeriu {{ currentQuestion.read_option }}. Confira a marcação na foto antes de confirmar.
          </p>
        </div>
        <dl class="review-hypothesis">
          <div><dt>Sugestão do sistema</dt><dd>{{ currentQuestion.read_option ?? 'Sem sugestão' }}</dd></div>
          <div><dt>Confiança</dt><dd>{{ currentQuestion.confidence === null ? 'Não calculada' : `${Math.round(currentQuestion.confidence * 100)}%` }}</dd></div>
          <div>
            <dt>Origem da leitura</dt>
            <dd>{{ currentQuestion.suggestion_source === 'yolo_boxes' ? 'Detecção YOLO' : currentQuestion.suggestion_source === 'image_analysis' ? 'Análise da imagem' : currentQuestion.ocr_was_run === null || currentQuestion.ocr_was_run === undefined ? 'Não registrada (leitura histórica)' : 'Detecção não concluída' }}</dd>
          </div>
          <div>
            <dt>OCR executado</dt>
            <dd>{{ currentQuestion.ocr_was_run === true ? 'OCR executado' : currentQuestion.ocr_was_run === false ? 'OCR não executado' : 'Informação indisponível' }}</dd>
          </div>
          <div v-if="currentQuestion.ocr_was_run === true && currentQuestion.ocr_model_version">
            <dt>Leitor OCR</dt>
            <dd :title="currentQuestion.ocr_model_version">
              {{ ocrLabel(currentQuestion.ocr_model_version) }}
            </dd>
          </div>
          <div v-if="currentQuestion.read_option === null">
            <dt>Motivo da falha</dt>
            <dd>
              {{ detectionFailureMessage(currentQuestion.uncertainty_reason) }}
            </dd>
          </div>
        </dl>
        <p v-if="canResolveCurrentQuestion">
          Escolha a resposta final para esta questão.
        </p>
        <p v-else>
          Envie uma foto completa para liberar a revisão das respostas.
        </p>
        <div
          class="decision-options"
          :aria-busy="resolveMutation.isPending.value || linkMutation.isPending.value"
        >
          <button
            v-for="option in currentQuestion.valid_options"
            :key="option"
            type="button"
            class="button-secondary decision-option"
            :disabled="resolveMutation.isPending.value || linkMutation.isPending.value || !imageLoaded || !canResolveCurrentQuestion"
            @click="chooseDecision(option as ManualDecision)"
          >
            {{ option }}
          </button>
          <button
            type="button"
            class="button-secondary"
            :disabled="resolveMutation.isPending.value || linkMutation.isPending.value || !imageLoaded || !canResolveCurrentQuestion"
            @click="chooseDecision('BLANK')"
          >
            Em branco
          </button>
          <button
            type="button"
            class="button-secondary"
            :disabled="resolveMutation.isPending.value || linkMutation.isPending.value || !imageLoaded || !canResolveCurrentQuestion"
            @click="chooseDecision('ANNULLED')"
          >
            Anulada
          </button>
        </div>
        <p
          v-if="resolveMutation.isPending.value || linkMutation.isPending.value"
          role="status"
        >
          {{ linkMutation.isPending.value ? 'Vinculando região…' : 'Salvando decisão…' }}
        </p>
        <div
          v-if="saveError"
          class="refresh-error"
          role="alert"
        >
          <p>{{ saveError }}</p>
          <button
            type="button"
            class="button-secondary"
            :disabled="resolveMutation.isPending.value || linkMutation.isPending.value"
            @click="retrySave"
          >
            Tentar novamente
          </button>
        </div>
      </section>
    </div>

    <section
      v-else
      class="content-section state-panel"
      aria-labelledby="review-complete-heading"
    >
      <h2
        id="review-complete-heading"
        ref="completionHeading"
        tabindex="-1"
      >
        Revisão concluída
      </h2>
      <p>Todas as questões pendentes desta prova foram decididas.</p>
    </section>
    <p
      class="sr-only"
      role="status"
      aria-live="polite"
    >
      {{ liveMessage }}
    </p>
  </section>
</template>
