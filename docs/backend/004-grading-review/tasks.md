# Tarefas — Pipeline Stub de Correção e Revisão Manual de Incertezas

**Spec:** [spec.md](spec.md)

## Tarefas

- [ ] **T001 — Migrar a persistência e atualizar os schemas de submissão**
  - **Status:** pendente
  - **Atende:** REQ-006, AC-005
  - **Depende de:** Nenhuma.
  - **Verificação:** Aplicar o upgrade Alembic em banco isolado com dados da Spec 03. Conferir registros, chaves e restrições, nota inicialmente nula e suporte aos dois valores especiais. Documentar backup e restauração conforme a Fundação.
  - **Resultado:** [preencher ao concluir]

- [ ] **T002 — Implementar o contrato e o Stub de correção**
  - **Status:** pendente
  - **Atende:** REQ-001, REQ-002, AC-001
  - **Depende de:** Nenhuma.
  - **Verificação:** Em TDD, cobrir os quatro resultados determinísticos, alternativas de 2 a 26 opções, retorno à letra A, limiar inclusivo em 0.70 para alta confiança e rejeição de leituras inconsistentes.
  - **Resultado:** [preencher ao concluir]

- [ ] **T003 — Processar o lote e consolidar submissões sem pendências**
  - **Status:** pendente
  - **Atende:** REQ-002, REQ-003, REQ-005, REQ-007, AC-001, AC-002
  - **Depende de:** T001 e T002.
  - **Verificação:** Em TDD, cobrir lote misto, lote vazio, prova em rascunho, contadores, cálculo da nota, retry, chamadas concorrentes e rollback após falha intermediária.
  - **Resultado:** [preencher ao concluir]

- [ ] **T004 — Consultar a fila e resolver respostas em transação**
  - **Status:** pendente
  - **Atende:** REQ-004, REQ-005, REQ-007, AC-003, AC-004
  - **Depende de:** T003.
  - **Verificação:** Em TDD, cobrir prioridade e desempates, imagem existente, contadores, validação de opções customizadas, BLANK e ANNULLED com zero, nota arredondada, fechamento independente por submissão, decisões concorrentes e reenvios.
  - **Resultado:** [preencher ao concluir]

- [ ] **T005 — Verificar o backend e publicar o contrato no snapshot local**
  - **Status:** pendente
  - **Atende:** REQ-006, REQ-007, AC-005
  - **Depende de:** T003 e T004.
  - **Verificação:** Executar pytest, Ruff, checagem de formatação e mypy em Compose conforme o README. Conferir preflight CORS, erros e persistência após reinício em ambiente isolado. Exportar OpenAPI duas vezes e comparar os snapshots antes de gerar os tipos do front.
  - **Resultado:** [preencher ao concluir]
