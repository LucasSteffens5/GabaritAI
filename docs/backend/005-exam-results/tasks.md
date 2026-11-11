# Tarefas — Painel de Resultados e Espelho de Correção por Aluno

**Spec:** [spec.md](spec.md)

## Tarefas

- [x] **T001 — Disponibilizar o resumo da prova**
  - **Status:** concluída
  - **Atende:** REQ-001, AC-001
  - **Depende de:** Nenhuma
  - **Verificação:** Confirmar com prova vazia e lote misto as contagens, notas nulas e zero, média arredondada e isolamento por prova.
  - **Resultado:** concluída. `docker compose run --rm --no-deps backend uv run pytest tests/test_results.py -q` cobriu prova vazia, lote misto, nota nula e zero, arredondamento e isolamento.

- [x] **T002 — Disponibilizar a listagem paginada e filtrável**
  - **Status:** concluída
  - **Atende:** REQ-002, AC-002
  - **Depende de:** Nenhuma
  - **Verificação:** Combinar filtros, buscar trechos literais e conferir total e ordem em páginas com empates.
  - **Resultado:** concluída. Os testes HTTP cobrem status, busca Unicode literal sem distinção de caixa, filtros combinados e ordenação estável por ID.

- [x] **T003 — Disponibilizar o espelho auditável**
  - **Status:** concluída
  - **Atende:** REQ-003, AC-003
  - **Depende de:** Nenhuma
  - **Verificação:** Conferir os cruzamentos com o gabarito, as decisões humanas, a pendência e a foto reprovada.
  - **Resultado:** concluída. Os testes HTTP cobrem leitura, decisão manual, pendência incerta, gabarito, Quality Gate reprovado, branco e anulação.

- [x] **T004 — Validar compatibilidade e publicar o contrato no snapshot OpenAPI**
  - **Status:** concluída
  - **Atende:** REQ-004, AC-004
  - **Depende de:** T001, T002 e T003
  - **Verificação:** Conferir envelopes de erro e regressão das rotas existentes; comparar duas exportações OpenAPI e executar pytest, Ruff e mypy via Compose.
  - **Resultado:** concluída. `pytest` passou (68 testes); Ruff format/check e mypy passaram. Duas exportações OpenAPI tiveram SHA-256 idêntico; tipos do front regenerados.

## Verificação da implementação

Aplicar TDD aos comportamentos novos: registrar a falha esperada, implementar o mínimo e refatorar com a suíte verde. Executar as verificações pertinentes pelo [Docker Compose](../../../README.md) e registrar comandos, resultados e limitações.
