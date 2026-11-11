# Tarefas — Pipeline Stub de Correção e Revisão Manual de Incertezas

**Spec:** [spec.md](spec.md)

## Tarefas

- [x] **T001 — Integrar os contratos tipados de correção e revisão**
  - **Status:** concluída
  - **Atende:** REQ-001, REQ-002, REQ-003, REQ-005, REQ-006, AC-001, AC-003, AC-004
  - **Depende de:** [BACKEND-004 T005](../../backend/004-grading-review/tasks.md#tarefas).
  - **Verificação:** Gerar os tipos via Compose e, em TDD, verificar rotas, payload de decisão, resolução de image_url e uso do envelope de erros pelo cliente.
  - **Resultado:** O snapshot OpenAPI foi exportado duas vezes sem alteração (SHA-256 `69A1A19CA7733211697E84DCD8E9B67486EC6C6A724AD2A03DDDDF20835C89DB`) e `openapi-typescript` regenerou os tipos. O cliente tipado agora expõe lote, fila, decisão e resolução de URL da foto.

- [x] **T002 — Disparar a correção e mostrar o banner na triagem**
  - **Status:** concluída
  - **Atende:** REQ-001, REQ-002, REQ-007, AC-001, AC-002
  - **Depende de:** T001.
  - **Verificação:** Em TDD, testar disparo único, processamento, lote vazio, sucesso com e sem pendências, falha recuperável, atualização da listagem e totais da fila independente da paginação.
  - **Resultado:** A triagem bloqueia chamadas duplicadas durante o envio, invalida submissões e fila, exibe os totais do backend e separa erro recuperável de sucesso sem pendências. O Playwright verificou processamento real e abertura da revisão pelo banner.

- [x] **T003 — Ativar a rota de revisão e implementar o visualizador**
  - **Status:** concluída
  - **Atende:** REQ-003, REQ-004, REQ-007, AC-002, AC-004, AC-005
  - **Depende de:** T001.
  - **Verificação:** Em TDD, cobrir seleção na URL, estados da fila e falha da imagem. Verificar zoom, pan e restauração por teclado e ponteiro, contraste, alvos de toque e layout em 320, 833 e 834 px.
  - **Resultado:** A rota lazy seleciona a prova pela URL. A tela mostra foto e questão em split view a partir de 834 px, oferece zoom, pan por ponteiro e teclado e restaura o enquadramento entre submissões. O Playwright conferiu navegação por teclado e ausência de rolagem horizontal em 320, 833 e 834 px.

- [x] **T004 — Salvar decisões e avançar na fila**
  - **Status:** concluída
  - **Atende:** REQ-005, REQ-006, REQ-007, AC-003, AC-004, AC-005
  - **Depende de:** T001 e T003.
  - **Verificação:** Em TDD, testar opções da questão, BLANK, ANNULLED, bloqueio de duplo envio, contadores, avanço, foco, enquadramento, conflito, retry e troca de prova durante a gravação.
  - **Resultado:** As decisões por alternativa, `BLANK` e `ANNULLED` avançam conforme a fila do backend. Testes de componente cobrem salvamento, retry após 503 e recarga após 409. O fluxo E2E resolveu as pendências e confirmou `GRADED` e nota 7 na API.

- [x] **T005 — Verificar a jornada completa em Compose**
  - **Status:** concluída
  - **Atende:** REQ-001, REQ-002, REQ-003, REQ-004, REQ-005, REQ-006, REQ-007, AC-005
  - **Depende de:** T002, T003 e T004.
  - **Verificação:** Executar testes, typecheck, lint e build conforme o README. Exercitar com Playwright, API real e fotos sintéticas desde o upload até o encerramento da fila. Inspecionar carregamento da rota e acessibilidade do fluxo.
  - **Resultado:** Vitest **22 passed** em 5 arquivos; typecheck, ESLint e build passaram. Playwright **10 passed** com backend real e foto sintética de prova de 10 questões. Lighthouse na rota de revisão com fila: Performance 73, Accessibility 96, Best Practices 74, SEO 83, LCP 7.6 s e CLS 0. A medição usa Vite de desenvolvimento no Compose com throttling mobile simulado, não uma build de produção.
