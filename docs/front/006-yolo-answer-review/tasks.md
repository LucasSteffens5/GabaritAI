# Tarefas — FRONT-006

- [x] **T001 — Acompanhar trabalhos de correção**
  - Adicionar tipos OpenAPI do trabalho persistido e consultas de status.
  - Manter polling apenas durante `QUEUED` e `RUNNING` e oferecer retry após falha.
  - **Resultado:** A tela acompanha status e progresso, reassocia-se a trabalhos ativos e atualiza submissões e fila ao concluir.
- [x] **T002 — Exibir sugestões e exigir decisão humana**
  - Mostrar foto, hipótese e motivo, incluindo a ausência de sugestão.
  - Exigir alternativa, resposta em branco ou anulada por questão.
  - **Resultado:** Cada questão apresenta hipótese e contexto e requer decisão explícita.
- [x] **T003 — Atualizar resultados após processamento e revisão**
  - Invalidar lista/fila no momento correto e distinguir pendência de nota fechada.
  - Mostrar versão do modelo e os dados do espelho.
  - **Resultado:** O espelho apresenta situação, hipótese, decisão, gabarito, motivo e prefixos dos hashes dos pesos.
- [x] **T004 — Validar experiência ponta a ponta**
  - Testar processamento, polling, erro/retry, revisão, nota final, teclado e responsividade.
  - **Resultado:** Testes do componente cobrem polling, progresso e atualização da fila; os fluxos de revisão e espelho seguem cobertos pela suíte. Typecheck, lint e build passaram.
- [x] **T005 — Exibir proveniência OCR**
  - Apresentar a versão OCR junto à sugestão e no espelho de resultado.
  - **Resultado:** Campos de versão incluídos na API e nas vistas de revisão/resultado; tipos OpenAPI gerados e verificados com 28 testes, typecheck, lint e build.
