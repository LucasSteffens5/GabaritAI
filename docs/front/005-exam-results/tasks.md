# Tarefas — Painel de Resultados e Espelho de Correção por Aluno

**Spec:** [spec.md](spec.md)

## Tarefas

- [x] **T001 — Integrar cliente HTTP e tipos gerados**
  - **Status:** concluída
  - **Atende:** REQ-001, REQ-002, REQ-003, REQ-004, AC-001, AC-002, AC-003
  - **Depende de:** [BACKEND-005 T004](../../backend/005-exam-results/tasks.md#tarefas)
  - **Verificação:** Gerar tipos do snapshot pelo Compose e verificar parâmetros, DTOs e erros no cliente.
  - **Resultado:** concluída. Tipos regenerados de `front/openapi.json`; cliente transmite parâmetros e `AbortSignal`. `npm run typecheck` e teste do cliente passaram.

- [x] **T002 — Entregar seleção, cards e tabela de resultados**
  - **Status:** concluída
  - **Atende:** REQ-001, REQ-002, AC-001, AC-002
  - **Depende de:** T001
  - **Verificação:** Conferir seleção persistida, cards independentes, filtros, paginação, estados de consulta e troca de prova durante requisição.
  - **Resultado:** concluída. Teste Vue confirmou métricas independentes dos filtros, listagem filtrada, estados e troca de prova; build mantém `ResultsView` em chunk lazy.

- [x] **T003 — Entregar o diálogo de espelho e a foto**
  - **Status:** concluída
  - **Atende:** REQ-003, REQ-004, AC-003
  - **Depende de:** T002
  - **Verificação:** Conferir classificação e selo, falhas independentes de detalhe e foto, Escape e retorno de foco.
  - **Resultado:** concluída. Vitest e Playwright verificaram respostas manuais e pendentes, falhas de detalhe/foto, uso de teclado, Escape e retorno de foco.

- [x] **T004 — Validar o fluxo integrado e a acessibilidade**
  - **Status:** concluída
  - **Atende:** REQ-001, REQ-002, REQ-003, REQ-004, AC-004
  - **Depende de:** T002 e T003
  - **Verificação:** Usar API real e fotos sintéticas no Playwright via Compose; verificar teclado, responsividade e executar testes, tipos, lint e build.
  - **Resultado:** concluída. Vitest 25/25, typecheck, lint e build passaram; Playwright 11/11. Lighthouse no mobile simulado: performance 0,70, acessibilidade 1,00, FCP 0,6 s, LCP 7,6 s, CLS 0, TBT 260 ms e max-potential FID 180 ms. INP não foi medido; a avaliação usou o servidor Vite de desenvolvimento e não tem baseline comparável.

## Verificação da implementação

Aplicar TDD aos comportamentos novos: registrar a falha esperada, implementar o mínimo e refatorar com a suíte verde. Executar as verificações pertinentes pelo [Docker Compose](../../../README.md) e registrar comandos, resultados e limitações.
