# Tarefas — Gestão de Provas e Construtor de Gabarito

**Spec:** [spec.md](spec.md)

## Tarefas

- [x] **T001 — Integrar criação e navegação**
  - **Status:** concluída
  - **Atende:** REQ-001, AC-001
  - **Depende de:** [BACKEND-002 T003](../../backend/002-exam-management/tasks.md)
  - **Verificação:** Regenerar e versionar os tipos com npm run openapi:types em Compose, confirmando estabilidade ao repetir. Em TDD, cobrir campos e prévia, validação, falha de rede, envio duplicado e navegação entre criação, lista e detalhe.
  - **Resultado:** Concluída. OpenAPI e tipos TypeScript regenerados duas vezes com hashes estáveis. Vitest cobre prévia do intervalo, submissão e navegação, erro de rede com nova tentativa e bloqueio de submissão duplicada. Playwright com API real cobre abrir detalhe a partir da lista e criar pelo formulário.

- [x] **T002 — Editar, salvar e publicar pela grade**
  - **Status:** concluída
  - **Atende:** REQ-002, REQ-003, REQ-004, REQ-005, AC-002, AC-003, AC-004, AC-005
  - **Depende de:** T001
  - **Verificação:** Em TDD, verificar independência entre questões, redução com e sem perda de resposta, restauração do padrão, limpeza, pendências, erro com preservação do rascunho e publicação apenas após salvar a matriz completa. Verificar o modo de leitura após publicar.
  - **Resultado:** Concluída. Vitest cobre opções por questão, preservação/limpeza de resposta, retorno ao padrão, pendências, erro com recuperação explícita, publicação depois de salvar, modo de leitura, mudança de rota durante salvamento e bloqueio de envios repetidos. Playwright cobre salvar, publicar e reabrir a matriz persistida.

- [x] **T003 — Verificar a experiência integrada**
  - **Status:** concluída
  - **Atende:** AC-001, AC-003, AC-004, AC-005, AC-006
  - **Depende de:** T001 e T002
  - **Verificação:** Em Compose, executar Vitest, typecheck, ESLint e build. No Playwright com API real, criar, editar, salvar, recarregar e publicar. Verificar teclado, foco, anúncios e layout a 320 px e nos breakpoints da Spec 01. Inspecionar chunks e registrar a medição Lighthouse do editor com as condições do teste.
  - **Resultado:** Concluída. Vitest: 18 testes aprovados; `npm run typecheck`, `npm run lint` e `npm run build` aprovados em Compose. Playwright com API real: 7 testes aprovados; o fluxo do editor verifica teclado de rádio, anúncio, alvos de 44 px, ausência de overflow a 320 px e nos 15 breakpoints entre 320 e 1441 px. O build produziu chunks dinâmicos para criação (2,42 kB), lista (3,38 kB) e editor (6,33 kB). Lighthouse no editor com Vite de desenvolvimento em Compose e perfil mobile simulado: performance 65, acessibilidade 96, boas práticas 74, SEO 82, LCP 7467 ms, CLS 0, TBT 457 ms e INP indisponível. A medição não representa build de produção.
