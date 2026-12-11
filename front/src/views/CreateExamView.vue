<script setup lang="ts">
import { useMutation, useQueryClient } from '@tanstack/vue-query'
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import { createExam, type ApiClientError } from '../api/client'
import { userFriendlyApiError } from '../api/error-messages'

const router = useRouter()
const queryClient = useQueryClient()
const title = ref('')
const totalQuestions = ref(10)
const defaultOptionsCount = ref(4)
const optionPreview = computed(() => `A–${String.fromCharCode(64 + defaultOptionsCount.value)}`)
const optionCounts = Array.from({ length: 25 }, (_, index) => index + 2)

const createMutation = useMutation({
  mutationFn: () => createExam({
    title: title.value.trim(),
    total_questions: totalQuestions.value,
    default_options_count: defaultOptionsCount.value,
  }),
  onSuccess: async (exam) => {
    await queryClient.invalidateQueries({ queryKey: ['exams'] })
    await router.push(`/provas/${exam.id}`)
  },
})

const isSubmitting = computed(() => createMutation.isPending.value)
const errorMessage = computed(() => {
  const error = createMutation.error.value as ApiClientError | null
  if (!error) return ''
  return userFriendlyApiError(error, 'Não foi possível criar a prova. Confira os dados e tente novamente.')
})

function submitForm() {
  if (isSubmitting.value) return
  createMutation.mutate()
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
      Nova prova
    </h1>
    <p>Defina as questões e o padrão de alternativas para começar o gabarito.</p>
  </section>

  <form
    class="content-section exam-form"
    @submit.prevent="submitForm"
  >
    <label
      class="form-field"
      for="exam-title"
    >
      <span>Título da prova</span>
      <input
        id="exam-title"
        v-model="title"
        required
        maxlength="200"
        autocomplete="off"
      >
    </label>
    <div class="form-grid">
      <label
        class="form-field"
        for="total-questions"
      >
        <span>Total de questões</span>
        <input
          id="total-questions"
          v-model.number="totalQuestions"
          type="number"
          required
          min="1"
        >
      </label>
      <label
        class="form-field"
        for="default-options"
      >
        <span>Padrão de alternativas</span>
        <select
          id="default-options"
          v-model.number="defaultOptionsCount"
        >
          <option
            v-for="count in optionCounts"
            :key="count"
            :value="count"
          >
            {{ count }} opções
          </option>
        </select>
      </label>
    </div>
    <p class="muted-copy">
      Cada questão começa com as alternativas {{ optionPreview }}.
    </p>
    <p
      v-if="errorMessage"
      class="form-error"
      role="alert"
    >
      {{ errorMessage }}
    </p>
    <button
      class="button-primary"
      type="submit"
      :disabled="isSubmitting"
    >
      {{ isSubmitting ? 'Criando prova' : 'Criar prova' }}
    </button>
  </form>
</template>
