# Tarefas — Gestão de Provas e Construtor de Gabarito

**Spec:** [spec.md](spec.md)

## Tarefas

- [x] **T001 — Gerar, migrar e consultar a matriz completa**
  - **Status:** concluída
  - **Atende:** REQ-001, REQ-002, REQ-005, AC-001, AC-002
  - **Depende de:** BACKEND-001
  - **Verificação:** Em TDD, cobrir rollback da criação, `Location`, ordenação e paginação com matriz, upgrade com rascunhos vazios e parciais e preservação dos dados existentes. Cobrir a compatibilidade da rota legada.
  - **Resultado:** Concluída. `docker compose run --rm --no-deps backend uv run pytest` cobre criação, `Location`, matrizes ordenadas na lista e detalhe, paginação preservada, IDs existentes e semântica parcial da rota legada. `test_exam_creation_rolls_back_when_question_insert_fails` injeta falha de inserção em SQLite e confirma que prova e questões são revertidas juntas. `test_exam_matrix_migration_fills_only_missing_draft_questions` atualiza banco temporário de `ea69cfdfae2e` para `head`, completa rascunhos vazios e parciais, preserva a linha existente e não altera a prova publicada.

- [x] **T002 — Salvar e publicar o gabarito**
  - **Status:** concluída
  - **Atende:** REQ-003, REQ-004, AC-003, AC-004
  - **Depende de:** T001
  - **Verificação:** Em TDD, cobrir A–B, A–Z, E com quatro opções, null, retorno ao padrão, lote incompleto, números duplicados ou fora da prova, rollback, repetição de publicação, edição de publicada e concorrência entre salvar e publicar.
  - **Resultado:** Concluída. Os testes HTTP em SQLite cobrem A–B, A–Z, `E` com quatro opções, `null`, retorno ao padrão, lote incompleto, números repetidos/fora da prova e preservação do estado em falhas. Também cobrem publicação incompleta, publicação idempotente, bloqueio após publicar e corrida entre salvamento e publicação. Uma regressão da rota legada demonstrou falha antes da correção e passou depois; o timestamp muda somente quando a matriz persistida muda.

- [x] **T003 — Verificar a entrega e exportar o contrato**
  - **Status:** concluída
  - **Atende:** AC-005
  - **Depende de:** T001 e T002
  - **Verificação:** Em Compose, executar pytest, Ruff format/check e mypy. Aplicar a migração em banco isolado a partir da Spec 01. Exportar OpenAPI conforme o README e repetir a exportação para confirmar estabilidade. Entregar o snapshot para FRONT-002 T001.
  - **Resultado:** Concluída. `docker compose run --rm --no-deps backend uv run pytest`, `ruff format --check src tests migrations`, `ruff check src tests migrations` e `mypy src/gabaritai` aprovados. Migração verificada em SQLite temporário desde a revisão da Spec 01. Duas exportações OpenAPI e gerações TypeScript produziram snapshots estáveis; SHA-256 de `front/openapi.json`: `7C5E1285A7C08F3FDCA6CE0BB7BA2CBE033AFD8AD86BDBD16EADEE06FFBCDDFA`; SHA-256 de `front/src/api/openapi.ts`: `B416BE8E8428D8B66E72E0B13F16E4B6AD4B0AC5E45DD962850C62937DA381EB`. Pytest emitiu somente um aviso de depreciação da integração Starlette TestClient/httpx.
