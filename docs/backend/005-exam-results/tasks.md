# Tarefas — Painel de Resultados e Espelho de Correção por Aluno

**Spec:** [spec.md](spec.md)

## Tarefas

- [ ] **T001 — Disponibilizar o resumo da prova**
  - **Status:** pendente
  - **Atende:** REQ-001, AC-001
  - **Depende de:** Nenhuma
  - **Verificação:** Confirmar com prova vazia e lote misto as contagens, notas nulas e zero, média arredondada e isolamento por prova.
  - **Resultado:** [preencher ao concluir]

- [ ] **T002 — Disponibilizar a listagem paginada e filtrável**
  - **Status:** pendente
  - **Atende:** REQ-002, AC-002
  - **Depende de:** Nenhuma
  - **Verificação:** Combinar filtros, buscar trechos literais e conferir total e ordem em páginas com empates.
  - **Resultado:** [preencher ao concluir]

- [ ] **T003 — Disponibilizar o espelho auditável**
  - **Status:** pendente
  - **Atende:** REQ-003, AC-003
  - **Depende de:** Nenhuma
  - **Verificação:** Conferir os cruzamentos com o gabarito, as decisões humanas, a pendência e a foto reprovada.
  - **Resultado:** [preencher ao concluir]

- [ ] **T004 — Validar compatibilidade e publicar o contrato no snapshot OpenAPI**
  - **Status:** pendente
  - **Atende:** REQ-004, AC-004
  - **Depende de:** T001, T002 e T003
  - **Verificação:** Conferir envelopes de erro e regressão das rotas existentes; comparar duas exportações OpenAPI e executar pytest, Ruff e mypy via Compose.
  - **Resultado:** [preencher ao concluir]

## Verificação da implementação

Aplicar TDD aos comportamentos novos: registrar a falha esperada, implementar o mínimo e refatorar com a suíte verde. Executar as verificações pertinentes pelo [Docker Compose](../../../README.md) e registrar comandos, resultados e limitações.
