# Tarefas — Gestão de Provas e Construtor de Gabarito

**Spec:** [spec.md](spec.md)

## Tarefas

- [ ] **T001 — Gerar, migrar e consultar a matriz completa**
  - **Status:** pendente
  - **Atende:** REQ-001, REQ-002, REQ-005, AC-001, AC-002
  - **Depende de:** BACKEND-001
  - **Verificação:** Em TDD, cobrir rollback da criação, Location, ordenação e paginação com matriz, upgrade com rascunhos vazios e parciais e preservação dos dados existentes. Cobrir a compatibilidade da rota legada.
  - **Resultado:** Pendente. Registrar comandos, resultados e limitações ao executar.

- [ ] **T002 — Salvar e publicar o gabarito**
  - **Status:** pendente
  - **Atende:** REQ-003, REQ-004, AC-003, AC-004
  - **Depende de:** T001
  - **Verificação:** Em TDD, cobrir A–B, A–Z, E com quatro opções, null, retorno ao padrão, lote incompleto, números duplicados ou fora da prova, rollback, repetição de publicação, edição de publicada e concorrência entre salvar e publicar.
  - **Resultado:** Pendente. Registrar comandos, resultados e limitações ao executar.

- [ ] **T003 — Verificar a entrega e exportar o contrato**
  - **Status:** pendente
  - **Atende:** AC-005
  - **Depende de:** T001 e T002
  - **Verificação:** Em Compose, executar pytest, Ruff format/check e mypy. Aplicar a migração em banco isolado a partir da Spec 01. Exportar OpenAPI conforme o README e repetir a exportação para confirmar estabilidade. Entregar o snapshot para FRONT-002 T001.
  - **Resultado:** Pendente. Registrar comandos, resultados e limitações ao executar.
