# Tarefas — Pipeline Stub de Correção e Revisão Manual de Incertezas

**Spec:** [spec.md](spec.md)

## Tarefas

- [ ] **T001 — Integrar os contratos tipados de correção e revisão**
  - **Status:** pendente
  - **Atende:** REQ-001, REQ-002, REQ-003, REQ-005, REQ-006, AC-001, AC-003, AC-004
  - **Depende de:** [BACKEND-004 T005](../../backend/004-grading-review/tasks.md#tarefas).
  - **Verificação:** Gerar os tipos via Compose e, em TDD, verificar rotas, payload de decisão, resolução de image_url e uso do envelope de erros pelo cliente.
  - **Resultado:** [preencher ao concluir]

- [ ] **T002 — Disparar a correção e mostrar o banner na triagem**
  - **Status:** pendente
  - **Atende:** REQ-001, REQ-002, REQ-007, AC-001, AC-002
  - **Depende de:** T001.
  - **Verificação:** Em TDD, testar disparo único, processamento, lote vazio, sucesso com e sem pendências, falha recuperável, atualização da listagem e totais da fila independente da paginação.
  - **Resultado:** [preencher ao concluir]

- [ ] **T003 — Ativar a rota de revisão e implementar o visualizador**
  - **Status:** pendente
  - **Atende:** REQ-003, REQ-004, REQ-007, AC-002, AC-004, AC-005
  - **Depende de:** T001.
  - **Verificação:** Em TDD, cobrir seleção na URL, estados da fila e falha da imagem. Verificar zoom, pan e restauração por teclado e ponteiro, contraste, alvos de toque e layout em 320, 833 e 834 px.
  - **Resultado:** [preencher ao concluir]

- [ ] **T004 — Salvar decisões e avançar na fila**
  - **Status:** pendente
  - **Atende:** REQ-005, REQ-006, REQ-007, AC-003, AC-004, AC-005
  - **Depende de:** T001 e T003.
  - **Verificação:** Em TDD, testar opções da questão, BLANK, ANNULLED, bloqueio de duplo envio, contadores, avanço, foco, enquadramento, conflito, retry e troca de prova durante a gravação.
  - **Resultado:** [preencher ao concluir]

- [ ] **T005 — Verificar a jornada completa em Compose**
  - **Status:** pendente
  - **Atende:** REQ-001, REQ-002, REQ-003, REQ-004, REQ-005, REQ-006, REQ-007, AC-005
  - **Depende de:** T002, T003 e T004.
  - **Verificação:** Executar testes, typecheck, lint e build conforme o README. Exercitar com Playwright, API real e fotos sintéticas desde o upload até o encerramento da fila. Inspecionar carregamento da rota e acessibilidade do fluxo.
  - **Resultado:** [preencher ao concluir]
