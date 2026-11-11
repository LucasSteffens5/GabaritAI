# Tarefas — Gestão de Provas e Construtor de Gabarito

**Spec:** [spec.md](spec.md)

## Tarefas

- [ ] **T001 — Integrar criação e navegação**
  - **Status:** pendente
  - **Atende:** REQ-001, AC-001
  - **Depende de:** [BACKEND-002 T003](../../backend/002-exam-management/tasks.md)
  - **Verificação:** Regenerar e versionar os tipos com npm run openapi:types em Compose, confirmando estabilidade ao repetir. Em TDD, cobrir campos e prévia, validação, falha de rede, envio duplicado e navegação entre criação, lista e detalhe.
  - **Resultado:** Pendente. Registrar comandos, resultados e limitações ao executar.

- [ ] **T002 — Editar, salvar e publicar pela grade**
  - **Status:** pendente
  - **Atende:** REQ-002, REQ-003, REQ-004, REQ-005, AC-002, AC-003, AC-004, AC-005
  - **Depende de:** T001
  - **Verificação:** Em TDD, verificar independência entre questões, redução com e sem perda de resposta, restauração do padrão, limpeza, pendências, erro com preservação do rascunho e publicação apenas após salvar a matriz completa. Verificar o modo de leitura após publicar.
  - **Resultado:** Pendente. Registrar comandos, resultados e limitações ao executar.

- [ ] **T003 — Verificar a experiência integrada**
  - **Status:** pendente
  - **Atende:** AC-001, AC-003, AC-004, AC-005, AC-006
  - **Depende de:** T001 e T002
  - **Verificação:** Em Compose, executar Vitest, typecheck, ESLint e build. No Playwright com API real, criar, editar, salvar, recarregar e publicar. Verificar teclado, foco, anúncios e layout a 320 px e nos breakpoints da Spec 01. Inspecionar chunks e registrar a medição Lighthouse do editor com as condições do teste.
  - **Resultado:** Pendente. Registrar comandos, resultados e limitações ao executar.
