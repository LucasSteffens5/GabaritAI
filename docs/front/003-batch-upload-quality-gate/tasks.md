# Tarefas — Upload em Lote e Quality Gate de Imagens

**Spec:** [spec.md](spec.md)

## Tarefas

- [x] **F04 — Orientar o professor na correção das fotos reprovadas**
  - **Status:** concluída
  - **Atende:** REQ-007, AC-006
  - **Depende de:** [BACKEND-006](../../backend/006-real-image-quality-gate/spec.md).
  - **Verificação:** Playwright usa imagens sintéticas reprovadas por ângulo, escuridão, enquadramento e desfoque. Conferir badges, instruções correspondentes, substituição por foto aprovada, atualização de seção, anúncio de estado e foco.
  - **Resultado:** instruções por motivo adicionadas junto aos badges e conferidas por teclado. Playwright com backend real passou (11 testes); Vitest (25), typecheck, lint e build passaram no Compose.

- [x] **F01 — Integrar a navegação, a preparação do lote e o progresso**
  - **Status:** concluída
  - **Atende:** REQ-001, REQ-002, REQ-003, AC-001, AC-002, AC-003
  - **Depende de:** [B04](../../backend/003-batch-upload-quality-gate/tasks.md).
  - **Verificação:** testar o cliente multipart e os estados do formulário. Playwright cobre seleção e drag-and-drop, identificação por foto, retorno parcial e falha de resposta após commit, com atualização explícita da lista.
  - **Resultado:** OpenAPI e tipos regenerados. npm typecheck, lint e 7 testes unitários passaram. XHR mantém erros HTTP e reporta progresso determinado ou indeterminado.

- [x] **F02 — Mostrar a triagem e resolver reprovações**
  - **Status:** concluída
  - **Atende:** REQ-004, REQ-005, REQ-006, AC-004
  - **Depende de:** F01.
  - **Verificação:** Playwright cobre estados aprovado, reprovado e pendente, recarga, badges, ampliação e Escape com retorno de foco, substituição e exclusão com confirmação e foco recuperado. Verificar a troca de prova sem resposta obsoleta.
  - **Resultado:** fluxo integrado aprovado. O build manteve /upload em chunk lazy separado de 16,24 kB bruto e 5,55 kB gzip.

- [x] **F03 — Validar o fluxo integrado em Compose**
  - **Status:** concluída
  - **Atende:** REQ-006, AC-001, AC-002, AC-003, AC-004, AC-005
  - **Depende de:** F02.
  - **Verificação:** executar testes, lint, typecheck, build, suíte Playwright completa, OpenAPI e Lighthouse usando prova e imagem sintéticas. Conferir teclado e foco, grade em breakpoints de 320 a 1441 px e ausência de overflow.
  - **Resultado:** 19 testes Vitest e 9 testes Playwright passaram. Typecheck, lint e build passaram. Lighthouse no Chromium do container contra Vite e uma submissão sintética marcou performance 72, acessibilidade 100, boas práticas 74 e SEO 83. Métricas reportadas: LCP 7,6 s, FCP 0,6 s, CLS 0 e TBT 200 ms. INP não foi disponibilizado nessa execução.

## Observações

- Lighthouse mediu o servidor de desenvolvimento no Compose, uma única execução e dados sintéticos. Os números não representam comparação antes/depois.
- **Branch:** feat/batch-upload-quality-gate.
