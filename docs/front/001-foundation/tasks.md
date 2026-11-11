# Tarefas — App Shell, Navegação e Integração Base

**Spec:** [spec.md](spec.md)

Execução em Docker Compose. Status e resultados refletem os comandos, testes e inspeções concluídos nesta entrega; os fluxos de negócio futuros continuam informativos.

## Tarefas

- [x] **T001 — Configurar base Docker, Vue e ferramentas**
  - **Status:** concluída
  - **Atende:** REQ-001, REQ-009, AC-008
  - **Depende de:** Nenhuma
  - **Verificação:** Configurar Dockerfile Linux e Compose, Vue/TypeScript/Vite, dependências em package-lock e scripts de testes, tipos, lint e build; conferir npm ci no container e portas publicadas apenas em 127.0.0.1.
  - **Resultado:** `docker compose config --quiet` e `docker compose build` passaram. Node, npm ci e ferramentas são executados em containers; portas publicadas em `127.0.0.1`; `package-lock.json` versionado.

- [x] **T002 — Implementar tokens e shell responsivo**
  - **Status:** concluída
  - **Atende:** REQ-002, REQ-003, REQ-004, REQ-009, AC-002, AC-003
  - **Depende de:** T001
  - **Verificação:** Conferir tokens, corpo 17px, fontes locais, foco/pressionado e movimento reduzido; inspecionar larguras previstas, alvos de 44px e ausência de sombras/gradientes. Testar menu por interações com TDD.
  - **Resultado:** Shell preto/claro, paleta azul única, variáveis de design, tipografia do sistema e menu móvel implementados. Playwright confirmou ausência de overflow em 320–1441px e alvo do menu de pelo menos 44px; screenshots 320px/1440px inspecionados.

- [x] **T003 — Adicionar rotas e navegação acessível**
  - **Status:** concluída
  - **Atende:** REQ-002, REQ-004, REQ-008, REQ-009, AC-001, AC-003, AC-007
  - **Depende de:** T002
  - **Verificação:** Com TDD, verificar destinos, redirecionamento, 404, títulos, aria-current, salto/foco, Escape e fechamento do menu. Conferir páginas futuras, acesso direto, importações dinâmicas e recuperação de falha de módulo.
  - **Resultado:** Rotas dinâmicas, destinos futuros, redirect, 404, título, aria-current, Escape e link de salto implementados. Playwright confirmou foco de rota/salto; falha de import lazy exibe mensagem focada e ação de recarga.

- [x] **T004 — Gerar contratos e implementar cliente HTTP**
  - **Status:** concluída
  - **Atende:** REQ-005, REQ-009, AC-004, AC-005
  - **Depende de:** T001; BACKEND-001/T004 para gerar tipos
  - **Verificação:** Gerar snapshot/tipos OpenAPI e regenerar sem diff; testar com TDD HTTP/rede, erro não JSON, 204, FormData, URL de imagem, timeout de 30s com relógio controlado, cancelamento e liberação de recursos.
  - **Resultado:** Snapshot OpenAPI e tipos `openapi-typescript` versionados e estáveis na regeneração. Vitest cobre paginação, URL de imagem para origem da API, HTTP não JSON, falha de rede, 204, cancelamento e timeout de 30s.

- [x] **T005 — Integrar consultas e listagem de provas**
  - **Status:** concluída
  - **Atende:** REQ-006, REQ-007, REQ-008, REQ-009, AC-005, AC-006, AC-007
  - **Depende de:** T003, T004
  - **Verificação:** Vitest/Vue Test Utils com TDD cobrem estados, paginação, retry explícito, atualização sem bloqueio, cancelamento e respostas fora de ordem. Conferir cache por chave, indicador global e configuração de mutations sem retry.
  - **Resultado:** Vue Query é fonte única de cache; retry automático está desligado. Vitest cobre carregamento/vazio/sucesso/erro e retry explícito, conteúdo interpolado e troca de página sem apresentar linhas do offset anterior.

- [x] **T006 — Verificar integração e documentar execução**
  - **Status:** concluída
  - **Atende:** REQ-009, AC-001, AC-002, AC-003, AC-004, AC-008
  - **Depende de:** T005; BACKEND-001/T007 para integração real
  - **Verificação:** Executar testes, vue-tsc, ESLint e build; Playwright navega e lista provas sintéticas na API real isolada. Conferir teclado, larguras, acesso direto e chunks; medir /provas com Lighthouse ou WebPageTest e registrar ambiente/métricas/limites. Documentar execução, API base e geração de tipos.
  - **Resultado:** Vitest 10 passed; vue-tsc, ESLint e build Vite passaram. Playwright 6/6 integrou API real e confirmou navegação, teclado, fallback de rota e 11 larguras. Lighthouse mobile em Vite dev: performance 73, accessibility 95, best practices 74, SEO 82; LCP 7,0s, CLS 0, TBT 180ms, INP indisponível. Limitação e avisos de npm estão no README.

- [x] **T007 — Validar fluxo exclusivo em Docker Compose**
  - **Status:** concluída
  - **Atende:** REQ-010, AC-009
  - **Depende de:** T001, T006
  - **Verificação:** Conferir `docker compose config`, build reproduzível e todos os comandos de verificação no container. Executar Playwright com projeto/volumes próprios, confirmar proxy `/api` até `backend:8000` e verificar que portos publicados ficam restritos ao loopback.
  - **Resultado:** Instalação, tipos, verificações e build executaram em containers. E2E usou projeto e volume próprios, proxy `/api` para `backend:8000`, migração explícita e healthcheck aguardado; port bindings foram inspecionados com `host_ip: 127.0.0.1`.

## Registro TDD e comandos

- **Acesso por teclado:** red revelou que o link de salto não transferia foco para o conteúdo; green adicionou foco programático no `main` e o Playwright verificou o resultado.
- **Falha de rota lazy:** red mostrou que não havia recuperação visível após falha de import; green adicionou mensagem, foco e recarga; o teste Playwright confirmou a retomada após a rota voltar a carregar.
- Execução final em containers: `npm test` (10 passed), `npm run typecheck`, `npm run lint` e `npm run build` (aprovados); `npm run test:e2e` (6 passed).

## Referências entre áreas

- [Spec do backend](../../backend/001-foundation/spec.md) e [tarefas do backend](../../backend/001-foundation/tasks.md). Referências externas usam prefixo de área; IDs locais referem-se à spec acima.
