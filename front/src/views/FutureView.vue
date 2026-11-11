<script setup lang="ts">
import { useRoute } from 'vue-router'

const route = useRoute()
</script>

<template>
  <section class="page-intro">
    <p class="eyebrow">
      GabaritAI
    </p>
    <h1
      id="page-title"
      tabindex="-1"
    >
      {{ route.meta.title }}
    </h1>
    <p>{{ route.meta.purpose }}</p>
  </section>
  <section class="content-section future-panel">
    <span
      class="status-icon"
      aria-hidden="true"
    >i</span>
    <p>Funcionalidade prevista para uma próxima entrega.</p>
  </section>
</template>
