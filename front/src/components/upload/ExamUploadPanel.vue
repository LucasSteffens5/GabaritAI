<script setup lang="ts">
import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { RouterLink } from 'vue-router'
import {
  approveSubmissionQuality,
  deleteSubmission,
  fetchGradingJob,
  fetchReviewQueue,
  fetchSubmissions,
  gradeBatch,
  replaceSubmissionImage,
  resolveImageUrl,
  uploadBatch,
  type ApiClientError,
  type GradingJob,
  type ReviewQueue,
  type SubmissionSummary,
  type UploadProgress,
} from '../../api/client'
import {
  qualityFailureGuidance,
  qualityFailureLabel,
  userFriendlyApiError,
  userFriendlyApiMessage,
} from '../../api/error-messages'

interface PendingPhoto {
  id: number
  file: File
  previewUrl: string
  studentIdentifier: string
  error: string
}

const props = defineProps<{ examId: string }>()
const queryClient = useQueryClient()
const pendingPhotos = ref<PendingPhoto[]>([])
const nextPhotoId = ref(1)
const progress = ref<UploadProgress | null>(null)
const liveMessage = ref('')
const uploadError = ref('')
const uploadUncertain = ref(false)
const replacementErrors = ref<Record<string, string>>({})
const isDragging = ref(false)
const zoomedSubmission = ref<SubmissionSummary | null>(null)
const deleteTarget = ref<SubmissionSummary | null>(null)
const overrideTarget = ref<SubmissionSummary | null>(null)
const overrideResponsible = ref('')
const overrideJustification = ref('')
const overrideError = ref('')
const zoomDialog = ref<HTMLDialogElement | null>(null)
const deleteDialog = ref<HTMLDialogElement | null>(null)
const overrideDialog = ref<HTMLDialogElement | null>(null)
const zoomTrigger = ref<HTMLButtonElement | null>(null)
const deleteTrigger = ref<HTMLButtonElement | null>(null)
const overrideTrigger = ref<HTMLButtonElement | null>(null)
const fileInput = ref<HTMLInputElement | null>(null)
const gradingJobId = ref('')
const listKey = computed(() => ['submissions', props.examId] as const)
const queueKey = computed(() => ['review-queue', props.examId] as const)

const submissions = useInfiniteQuery({
  queryKey: listKey,
  initialPageParam: 0,
  queryFn: ({ pageParam, signal }) => fetchSubmissions(props.examId, pageParam, signal),
  getNextPageParam: (lastPage) => {
    const nextOffset = lastPage.offset + lastPage.limit
    return nextOffset < lastPage.total ? nextOffset : undefined
  },
})
const allSubmissions = computed(() => submissions.data.value?.pages.flatMap((page) => page.items) ?? [])
const reviewQueue = useQuery<ReviewQueue, ApiClientError>({
  queryKey: queueKey,
  queryFn: ({ signal }) => fetchReviewQueue(props.examId, signal),
})
const gradingJob = useQuery<GradingJob, ApiClientError>({
  queryKey: computed(() => ['grading-job', props.examId, gradingJobId.value]),
  queryFn: ({ signal }) => fetchGradingJob(props.examId, gradingJobId.value, signal),
  enabled: computed(() => gradingJobId.value !== ''),
  refetchInterval: (query) => {
    const status = query.state.data?.status
    return status === 'QUEUED' || status === 'RUNNING' ? 1_000 : false
  },
})
const approved = computed(() => allSubmissions.value.filter((item) =>
  item.quality_gate_status === 'APPROVED' || item.quality_override_at !== null,
))
const rejected = computed(() => allSubmissions.value.filter((item) =>
  item.quality_gate_status === 'REJECTED' && item.quality_override_at === null,
))
const awaiting = computed(() => allSubmissions.value.filter((item) => item.quality_gate_status === 'PENDING'))
const gradingMutation = useMutation<GradingJob, ApiClientError>({
  mutationFn: () => gradeBatch(props.examId),
  onSuccess: (job) => {
    gradingJobId.value = job.id
    liveMessage.value = 'Correção enviada para processamento.'
  },
})
const gradingPending = computed(() => {
  if (gradingMutation.isPending.value) return true
  const status = gradingJob.data.value?.status
  return Boolean(gradingJobId.value && (status === undefined || status === 'QUEUED' || status === 'RUNNING'))
})
watch(gradingJob.data, async (job) => {
  if (!job || job.status === 'QUEUED' || job.status === 'RUNNING') return
  if (job.status === 'FAILED') {
    liveMessage.value = userFriendlyApiMessage(
      'GRADING_FAILED',
      job.error_message,
      'A correção automática falhou. Tente novamente.',
    )
    return
  }
  liveMessage.value = job.processed_count === 0
    ? 'Não havia fotos aprovadas aguardando correção.'
    : job.pending_question_count === 0
      ? 'Correção concluída sem questões pendentes.'
      : `Correção concluída. ${job.pending_question_count} questões aguardam revisão.`
  await Promise.all([
    queryClient.invalidateQueries({ queryKey: listKey.value }),
    queryClient.invalidateQueries({ queryKey: queueKey.value }),
  ])
})
const uploadMutation = useMutation({
  mutationFn: ({ entries, signal }: { entries: PendingPhoto[]; signal: AbortSignal }) => uploadBatch(
    props.examId,
    entries.map(({ file, studentIdentifier }) => ({ image: file, studentIdentifier })),
    (value) => { progress.value = value },
    signal,
  ),
  onSuccess: (result, variables) => {
    const savedIndexes = new Set(result.items.map((item) => item.index))
    const errors = new Map(result.errors.map((item) => [
      item.index,
      userFriendlyApiMessage(item.code, item.message, 'Não foi possível salvar esta foto.'),
    ]))
    pendingPhotos.value = pendingPhotos.value.flatMap((photo) => {
      const index = variables.entries.findIndex((entry) => entry.id === photo.id)
      if (index < 0) return [photo]
      if (savedIndexes.has(index)) {
        URL.revokeObjectURL(photo.previewUrl)
        return []
      }
      return [{ ...photo, error: errors.get(index) ?? 'Não foi possível salvar esta foto.' }]
    })
    uploadError.value = ''
    uploadUncertain.value = false
    liveMessage.value = `${result.items.length} fotos salvas. ${result.errors.length} fotos precisam de atenção.`
    progress.value = null
    void queryClient.invalidateQueries({ queryKey: listKey.value })
  },
  onError: (error: ApiClientError) => {
    uploadError.value = errorMessage(error)
    uploadUncertain.value = error.kind === 'network' || error.kind === 'timeout' || error.kind === 'invalid-response'
    progress.value = null
  },
})
const replaceMutation = useMutation({
  mutationFn: ({ item, file, signal }: {
    item: SubmissionSummary
    file: File
    signal: AbortSignal
  }) => replaceSubmissionImage(
    item.id,
    file,
    (value) => { progress.value = value },
    signal,
    item.image_revision,
  ),
  onMutate: ({ item }) => {
    delete replacementErrors.value[item.id]
  },
  onSuccess: (_, variables) => {
    progress.value = null
    delete replacementErrors.value[variables.item.id]
    liveMessage.value = 'Foto substituída.'
    void queryClient.invalidateQueries({ queryKey: listKey.value })
    void queryClient.invalidateQueries({ queryKey: queueKey.value })
  },
  onError: (error: ApiClientError, variables) => {
    progress.value = null
    replacementErrors.value[variables.item.id] = errorMessage(error)
  },
})
const deleteMutation = useMutation({
  mutationFn: (item: SubmissionSummary) => deleteSubmission(item.id),
  onSuccess: async () => {
    deleteDialog.value?.close()
    deleteTarget.value = null
    await queryClient.invalidateQueries({ queryKey: listKey.value })
    await nextTick()
    document.getElementById('rejected-heading')?.focus()
    liveMessage.value = 'Envio excluído do lote.'
  },
  onError: (error: ApiClientError) => {
    liveMessage.value = errorMessage(error)
  },
})
const overrideMutation = useMutation<SubmissionSummary, ApiClientError, SubmissionSummary>({
  mutationFn: (item) => approveSubmissionQuality(item.id, {
    responsible_name: overrideResponsible.value.trim(),
    justification: overrideJustification.value.trim(),
    expected_image_revision: item.image_revision,
  }),
  onSuccess: async () => {
    overrideDialog.value?.close()
    overrideError.value = ''
    await queryClient.invalidateQueries({ queryKey: listKey.value })
    await queryClient.invalidateQueries({ queryKey: queueKey.value })
    liveMessage.value = 'Foto aprovada pelo professor. Ela está disponível para correção e ainda precisará de revisão humana.'
  },
  onError: (error) => {
    overrideError.value = errorMessage(error)
    if (error.kind === 'http' && error.status === 409) {
      void queryClient.invalidateQueries({ queryKey: listKey.value })
    }
  },
})

function errorMessage(error: ApiClientError): string {
  return userFriendlyApiError(error, 'Não foi possível concluir a operação. Tente novamente.')
}

function gradeErrorMessage(): string {
  const job = gradingJob.data.value
  if (job?.status === 'FAILED') {
    return userFriendlyApiMessage(
      'GRADING_FAILED',
      job.error_message,
      'A correção automática falhou. Tente novamente.',
    )
  }
  if (gradingJob.isError.value && gradingJob.error.value) {
    return errorMessage(gradingJob.error.value)
  }
  const error = gradingMutation.error.value
  if (!error) return ''
  return userFriendlyApiError(error, 'Não foi possível iniciar a correção. Tente novamente.')
}

function addFiles(files: FileList | readonly File[]) {
  const added = Array.from(files).map((file) => ({
    id: nextPhotoId.value++,
    file,
    previewUrl: URL.createObjectURL(file),
    studentIdentifier: '',
    error: '',
  }))
  if (pendingPhotos.value.length + added.length > 20) {
    for (const photo of added) URL.revokeObjectURL(photo.previewUrl)
    uploadError.value = 'O lote aceita até 20 fotos.'
    return
  }
  const totalBytes = [...pendingPhotos.value, ...added].reduce((total, photo) => total + photo.file.size, 0)
  if (totalBytes > 50 * 1024 * 1024) {
    for (const photo of added) URL.revokeObjectURL(photo.previewUrl)
    uploadError.value = 'O lote aceita até 50 MiB de imagens.'
    return
  }
  uploadError.value = ''
  pendingPhotos.value = [...pendingPhotos.value, ...added]
}

function removePhoto(photo: PendingPhoto) {
  URL.revokeObjectURL(photo.previewUrl)
  pendingPhotos.value = pendingPhotos.value.filter((item) => item.id !== photo.id)
}

function openPicker() {
  fileInput.value?.click()
}

function onFileSelection(event: Event) {
  const input = event.target as HTMLInputElement
  if (input.files) addFiles(input.files)
  input.value = ''
}

function onDrop(event: DragEvent) {
  isDragging.value = false
  if (event.dataTransfer?.files) addFiles(event.dataTransfer.files)
}

function submitBatch() {
  if (uploadMutation.isPending.value || !pendingPhotos.value.length) return
  if (pendingPhotos.value.some((photo) => !photo.studentIdentifier.trim())) {
    uploadError.value = 'Informe o identificador de cada aluno.'
    return
  }
  uploadError.value = ''
  uploadMutation.mutate({ entries: [...pendingPhotos.value], signal: new AbortController().signal })
}

function updateIdentifier(photoId: number, value: string) {
  const photo = pendingPhotos.value.find((item) => item.id === photoId)
  if (photo) photo.studentIdentifier = value
}

function setReplacement(item: SubmissionSummary, event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file) return
  replaceMutation.mutate({ item, file, signal: new AbortController().signal })
}

function openQualityOverride(item: SubmissionSummary, event: Event) {
  overrideTarget.value = item
  overrideResponsible.value = ''
  overrideJustification.value = ''
  overrideError.value = ''
  overrideTrigger.value = event.currentTarget as HTMLButtonElement
  void nextTick(() => overrideDialog.value?.showModal())
}

function closeQualityOverride() {
  overrideTarget.value = null
  overrideError.value = ''
  void nextTick(() => overrideTrigger.value?.focus())
}

function confirmQualityOverride() {
  const item = overrideTarget.value
  const responsibleName = overrideResponsible.value.trim()
  const justification = overrideJustification.value.trim()
  if (!item || overrideMutation.isPending.value) return
  if (responsibleName.length < 2 || justification.length < 8) {
    overrideError.value = 'Informe o nome do responsável e uma justificativa de pelo menos 8 caracteres.'
    return
  }
  overrideError.value = ''
  overrideMutation.mutate(item)
}

function openZoom(item: SubmissionSummary, event: Event) {
  zoomedSubmission.value = item
  zoomTrigger.value = event.currentTarget as HTMLButtonElement
  void nextTick(() => zoomDialog.value?.showModal())
}

function closeZoom() {
  zoomedSubmission.value = null
  void nextTick(() => zoomTrigger.value?.focus())
}

function openDelete(item: SubmissionSummary, event: Event) {
  deleteTarget.value = item
  deleteTrigger.value = event.currentTarget as HTMLButtonElement
  void nextTick(() => deleteDialog.value?.showModal())
}

function closeDelete() {
  deleteTarget.value = null
  void nextTick(() => deleteTrigger.value?.focus())
}

function confirmDelete() {
  if (deleteTarget.value) deleteMutation.mutate(deleteTarget.value)
}

function imageUrl(item: SubmissionSummary): string {
  const url = new URL(resolveImageUrl(item.image_url))
  url.searchParams.set('updated', item.updated_at ?? item.created_at ?? item.id)
  return url.toString()
}

onBeforeUnmount(() => {
  for (const photo of pendingPhotos.value) URL.revokeObjectURL(photo.previewUrl)
})
</script>
<template>
  <section
    class="content-section upload-preparation"
    aria-labelledby="upload-heading"
  >
    <div class="section-heading">
      <h2 id="upload-heading">
        Fotos do lote
      </h2>
      <span class="muted-copy">JPEG ou PNG · até 10 MiB e 25 MP por foto · até 20 fotos</span>
    </div>
    <div
      class="upload-dropzone"
      :class="{ 'is-dragging': isDragging }"
      @dragenter.prevent="isDragging = true"
      @dragover.prevent="isDragging = true"
      @dragleave.prevent="isDragging = false"
      @drop.prevent="onDrop"
    >
      <p>Arraste as fotos para esta área</p>
      <button
        type="button"
        class="button-secondary"
        @click="openPicker"
      >
        Selecionar fotos
      </button>
      <input
        ref="fileInput"
        class="sr-only"
        type="file"
        accept="image/jpeg,image/png"
        multiple
        aria-label="Selecionar fotos"
        @change="onFileSelection"
      >
      <p class="muted-copy">
        O lote aceita até 50 MiB no total.
      </p>
    </div>

    <ul
      v-if="pendingPhotos.length"
      class="pending-photo-list"
    >
      <li
        v-for="photo in pendingPhotos"
        :key="photo.id"
        class="pending-photo"
      >
        <img
          :src="photo.previewUrl"
          :alt="`Prévia de ${photo.file.name}`"
        >
        <div class="pending-photo-fields">
          <label class="form-field">
            Identificador do aluno
            <input
              :value="photo.studentIdentifier"
              required
              maxlength="200"
              autocomplete="off"
              :aria-label="`Identificador do aluno para ${photo.file.name}`"
              @input="updateIdentifier(photo.id, ($event.target as HTMLInputElement).value)"
            >
          </label>
          <p
            v-if="photo.error"
            role="alert"
          >
            {{ photo.error }}
          </p>
        </div>
        <button
          type="button"
          class="text-button"
          :aria-label="`Remover ${photo.file.name} da seleção`"
          :disabled="uploadMutation.isPending.value"
          @click="removePhoto(photo)"
        >
          Remover
        </button>
      </li>
    </ul>

    <div class="upload-actions">
      <button
        type="button"
        class="button-primary"
        :disabled="!pendingPhotos.length || uploadMutation.isPending.value"
        @click="submitBatch"
      >
        {{ uploadMutation.isPending.value ? 'Enviando lote' : 'Enviar lote' }}
      </button>
      <p
        v-if="progress?.phase === 'uploading'"
        role="status"
        aria-live="polite"
      >
        <template v-if="progress.percent === null">
          Enviando fotos…
        </template>
        <template v-else>
          Enviando fotos… {{ progress.percent }}%
        </template>
      </p>
      <p
        v-else-if="progress?.phase === 'validating'"
        role="status"
        aria-live="polite"
      >
        Validando imagens…
      </p>
    </div>
    <p
      v-if="uploadError"
      role="alert"
      class="form-error"
    >
      {{ uploadError }}
    </p>
    <div
      v-if="uploadUncertain"
      class="refresh-error"
    >
      <p>O servidor pode ter recebido as fotos. Atualize a lista antes de tentar novamente.</p>
      <button
        type="button"
        class="button-secondary"
        @click="submissions.refetch()"
      >
        Atualizar lista
      </button>
    </div>
  </section>

  <section
    class="grading-actions"
    aria-label="Correção automática"
  >
    <button
      type="button"
      class="button-primary"
      :disabled="gradingPending"
      @click="gradingMutation.mutate()"
    >
      {{ gradingPending ? (gradingJob.data.value?.status === 'QUEUED' ? 'Na fila de correção…' : 'Corrigindo fotos…') : 'Corrigir fotos aprovadas' }}
    </button>
    <p
      v-if="gradingPending"
      role="status"
    >
      {{ gradingJob.data.value?.processed_count ?? 0 }} fotos processadas. A correção continua mesmo se esta tela for fechada.
    </p>
    <p
      v-if="gradingMutation.isError.value || gradingJob.isError.value || gradingJob.data.value?.status === 'FAILED'"
      role="alert"
      class="form-error"
    >
      {{ gradeErrorMessage() }}
    </p>
  </section>

  <section
    v-if="reviewQueue.data.value?.pending_question_count"
    class="review-alert"
    aria-labelledby="review-alert-heading"
  >
    <div>
      <h2 id="review-alert-heading">
        Revisão humana pendente
      </h2>
      <p>
        {{ reviewQueue.data.value.pending_submission_count }} folhas de resposta e
        {{ reviewQueue.data.value.pending_question_count }} questões aguardam revisão.
      </p>
    </div>
    <RouterLink
      class="review-alert-link"
      :to="`/revisao?examId=${examId}`"
    >
      Revisar pendências
    </RouterLink>
  </section>
  <p
    v-else-if="reviewQueue.isError.value"
    role="alert"
    class="refresh-error"
  >
    Não foi possível consultar a fila de revisão.
    <button
      type="button"
      class="text-button"
      @click="reviewQueue.refetch()"
    >
      Tentar novamente
    </button>
  </p>

  <section
    class="triage-section"
    aria-labelledby="approved-heading"
  >
    <div class="section-heading">
      <h2
        id="approved-heading"
        tabindex="-1"
      >
        Prontas para Correção
      </h2>
      <span class="muted-copy">{{ approved.length }} carregadas</span>
    </div>
    <p
      v-if="submissions.isPending.value"
      role="status"
    >
      Carregando envios…
    </p>
    <div
      v-else-if="submissions.isError.value"
      class="refresh-error"
      role="alert"
    >
      <p>Não foi possível carregar os envios desta prova.</p>
      <button
        type="button"
        class="button-secondary"
        @click="submissions.refetch()"
      >
        Tentar novamente
      </button>
    </div>
    <p
      v-else-if="!approved.length"
      class="muted-copy"
    >
      Nenhuma foto aprovada carregada.
    </p>
    <div
      v-else
      class="submission-grid"
    >
      <article
        v-for="item in approved"
        :key="item.id"
        class="submission-card"
      >
        <img
          :src="imageUrl(item)"
          :alt="`Foto enviada por ${item.student_identifier}`"
          loading="lazy"
        >
        <p class="student-identifier">
          {{ item.student_identifier }}
        </p>
        <p class="submission-status">
          {{ item.quality_override_by ? 'Aprovada pelo professor' : 'Aprovada pela triagem' }}
        </p>
        <p
          v-if="item.quality_override_reason"
          class="muted-copy"
        >
          Justificativa: {{ item.quality_override_reason }}
        </p>
        <ul
          v-if="item.quality_override_at"
          class="quality-reasons"
        >
          <li
            v-for="reason in item.quality_failure_reasons"
            :key="reason"
          >
            Triagem: {{ qualityFailureLabel(reason) }}
          </li>
        </ul>
        <p
          v-if="!item.coverage_complete"
          class="muted-copy"
        >
          A folha não contém todas as questões. Envie uma foto completa para substituir esta imagem.
        </p>
        <label
          v-if="!item.coverage_complete"
          class="button-secondary replacement-button"
        >
          Substituir foto completa
          <input
            type="file"
            accept="image/jpeg,image/png"
            :aria-label="`Substituir foto incompleta de ${item.student_identifier}`"
            :disabled="replaceMutation.isPending.value"
            @change="setReplacement(item, $event)"
          >
        </label>
        <p
          v-if="replacementErrors[item.id]"
          role="alert"
          class="form-error"
        >
          {{ replacementErrors[item.id] }}
        </p>
      </article>
    </div>
  </section>

  <section
    class="triage-section"
    aria-labelledby="rejected-heading"
  >
    <div class="section-heading">
      <h2
        id="rejected-heading"
        tabindex="-1"
      >
        Reprovadas no Quality Gate
      </h2>
      <span class="muted-copy">{{ rejected.length }} carregadas</span>
    </div>
    <p
      v-if="!submissions.isPending.value && !rejected.length"
      class="muted-copy"
    >
      Nenhuma foto reprovada carregada.
    </p>
    <div
      v-else
      class="submission-grid"
    >
      <article
        v-for="item in rejected"
        :key="item.id"
        class="submission-card"
      >
        <img
          :src="imageUrl(item)"
          :alt="`Foto enviada por ${item.student_identifier}`"
          loading="lazy"
        >
        <p class="student-identifier">
          {{ item.student_identifier }}
        </p>
        <ul
          class="quality-reasons"
          :aria-label="`Motivos da reprovação de ${item.student_identifier}`"
        >
          <li
            v-for="reason in item.quality_failure_reasons"
            :key="reason"
          >
            {{ qualityFailureLabel(reason) }}
          </li>
        </ul>
        <p class="muted-copy quality-guidance">
          {{ qualityFailureGuidance(item.quality_failure_reasons) }}
        </p>
        <p
          v-if="replacementErrors[item.id]"
          role="alert"
          class="form-error"
        >
          {{ replacementErrors[item.id] }}
        </p>
        <div class="submission-actions">
          <button
            type="button"
            class="button-secondary"
            @click="openZoom(item, $event)"
          >
            Ampliar foto
          </button>
          <label class="button-secondary replacement-button">
            Reenviar foto
            <input
              type="file"
              accept="image/jpeg,image/png"
              :aria-label="`Reenviar foto de ${item.student_identifier}`"
              :disabled="replaceMutation.isPending.value"
              @change="setReplacement(item, $event)"
            >
          </label>
          <button
            type="button"
            class="button-primary"
            :disabled="overrideMutation.isPending.value"
            @click="openQualityOverride(item, $event)"
          >
            Aprovar mesmo assim
          </button>
          <button
            type="button"
            class="text-button"
            @click="openDelete(item, $event)"
          >
            Excluir
          </button>
        </div>
      </article>
    </div>
  </section>

  <section
    v-if="awaiting.length"
    class="triage-section"
    aria-labelledby="awaiting-heading"
  >
    <div class="section-heading">
      <h2 id="awaiting-heading">
        Aguardando avaliação
      </h2>
      <span class="muted-copy">{{ awaiting.length }} carregadas</span>
    </div>
    <div class="submission-grid">
      <article
        v-for="item in awaiting"
        :key="item.id"
        class="submission-card"
      >
        <img
          :src="imageUrl(item)"
          :alt="`Foto enviada por ${item.student_identifier}`"
          loading="lazy"
        >
        <p class="student-identifier">
          {{ item.student_identifier }}
        </p>
        <p class="submission-status">
          Aguardando avaliação
        </p>
      </article>
    </div>
  </section>

  <p
    v-if="submissions.hasNextPage.value"
    class="load-more"
  >
    <button
      type="button"
      class="button-secondary"
      :disabled="submissions.isFetchingNextPage.value"
      @click="submissions.fetchNextPage()"
    >
      {{ submissions.isFetchingNextPage.value ? 'Carregando envios' : 'Carregar mais' }}
    </button>
  </p>
  <p
    class="sr-only"
    role="status"
    aria-live="polite"
  >
    {{ liveMessage }}
  </p>

  <dialog
    ref="zoomDialog"
    class="image-dialog"
    aria-labelledby="zoom-title"
    @close="closeZoom"
  >
    <div class="dialog-heading">
      <h2 id="zoom-title">
        Foto de {{ zoomedSubmission?.student_identifier }}
      </h2>
      <button
        type="button"
        class="button-icon-close"
        aria-label="Fechar foto ampliada"
        @click="zoomDialog?.close()"
      >
        ×
      </button>
    </div>
    <ul
      v-if="zoomedSubmission?.quality_failure_reasons.length"
      class="quality-reasons"
      :aria-label="`Motivos da triagem de ${zoomedSubmission.student_identifier}`"
    >
      <li
        v-for="reason in zoomedSubmission.quality_failure_reasons"
        :key="reason"
      >
        {{ qualityFailureLabel(reason) }}
      </li>
    </ul>
    <img
      v-if="zoomedSubmission"
      :src="imageUrl(zoomedSubmission)"
      :alt="`Foto enviada por ${zoomedSubmission.student_identifier}`"
    >
  </dialog>

  <dialog
    ref="deleteDialog"
    class="confirm-dialog"
    aria-labelledby="delete-title"
    @close="closeDelete"
  >
    <h2 id="delete-title">
      Excluir envio?
    </h2>
    <p>A foto de {{ deleteTarget?.student_identifier }} será removida do lote.</p>
    <p
      v-if="deleteMutation.isError.value"
      role="alert"
      class="form-error"
    >
      {{ liveMessage }}
    </p>
    <div class="dialog-actions">
      <button
        type="button"
        class="button-secondary"
        @click="deleteDialog?.close()"
      >
        Cancelar
      </button>
      <button
        type="button"
        class="button-primary"
        :disabled="deleteMutation.isPending.value"
        @click="confirmDelete"
      >
        {{ deleteMutation.isPending.value ? 'Excluindo' : 'Confirmar exclusão' }}
      </button>
    </div>
  </dialog>

  <dialog
    ref="overrideDialog"
    class="confirm-dialog"
    aria-labelledby="override-title"
    @close="closeQualityOverride"
  >
    <h2 id="override-title">
      Aprovar foto mesmo assim?
    </h2>
    <p>
      A triagem recusou a foto de {{ overrideTarget?.student_identifier }}.
      A aprovação autoriza o processamento, mas não publica uma nota.
    </p>
    <ul
      v-if="overrideTarget?.quality_failure_reasons.length"
      class="quality-reasons"
    >
      <li
        v-for="reason in overrideTarget.quality_failure_reasons"
        :key="reason"
      >
        {{ qualityFailureLabel(reason) }}
      </li>
    </ul>
    <label class="form-field">
      Responsável
      <input
        v-model="overrideResponsible"
        type="text"
        minlength="2"
        maxlength="120"
        autocomplete="name"
        required
      >
    </label>
    <label class="form-field">
      Justificativa breve
      <textarea
        v-model="overrideJustification"
        minlength="8"
        maxlength="500"
        rows="3"
        required
      />
    </label>
    <p
      v-if="overrideError"
      role="alert"
      class="form-error"
    >
      {{ overrideError }}
    </p>
    <div class="dialog-actions">
      <button
        type="button"
        class="button-secondary"
        @click="overrideDialog?.close()"
      >
        Cancelar
      </button>
      <button
        type="button"
        class="button-primary"
        :disabled="overrideMutation.isPending.value"
        @click="confirmQualityOverride"
      >
        {{ overrideMutation.isPending.value ? 'Salvando' : 'Confirmar aprovação' }}
      </button>
    </div>
  </dialog>
</template>
