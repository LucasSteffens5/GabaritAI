# Tarefas — Painel de Resultados e Espelho de Correção por Aluno

**Spec:** [spec.md](spec.md)

## Tarefas

- [ ] **T001 — Integrar cliente HTTP e tipos gerados**
  - **Status:** pendente
  - **Atende:** REQ-001, REQ-002, REQ-003, REQ-004, AC-001, AC-002, AC-003
  - **Depende de:** [BACKEND-005 T004](../../backend/005-exam-results/tasks.md#tarefas)
  - **Verificação:** Gerar tipos do snapshot pelo Compose e verificar parâmetros, DTOs e erros no cliente.
  - **Resultado:** [preencher ao concluir]

- [ ] **T002 — Entregar seleção, cards e tabela de resultados**
  - **Status:** pendente
  - **Atende:** REQ-001, REQ-002, AC-001, AC-002
  - **Depende de:** T001
  - **Verificação:** Conferir seleção persistida, cards independentes, filtros, paginação, estados de consulta e troca de prova durante requisição.
  - **Resultado:** [preencher ao concluir]

- [ ] **T003 — Entregar o diálogo de espelho e a foto**
  - **Status:** pendente
  - **Atende:** REQ-003, REQ-004, AC-003
  - **Depende de:** T002
  - **Verificação:** Conferir classificação e selo, falhas independentes de detalhe e foto, Escape e retorno de foco.
  - **Resultado:** [preencher ao concluir]

- [ ] **T004 — Validar o fluxo integrado e a acessibilidade**
  - **Status:** pendente
  - **Atende:** REQ-001, REQ-002, REQ-003, REQ-004, AC-004
  - **Depende de:** T002 e T003
  - **Verificação:** Usar API real e fotos sintéticas no Playwright via Compose; verificar teclado, responsividade e executar testes, tipos, lint e build.
  - **Resultado:** [preencher ao concluir]

## Verificação da implementação

Aplicar TDD aos comportamentos novos: registrar a falha esperada, implementar o mínimo e refatorar com a suíte verde. Executar as verificações pertinentes pelo [Docker Compose](../../../README.md) e registrar comandos, resultados e limitações.
