# Spec 01 — App Shell, Navegação e Integração Base

- **ID:** FRONT-001
- **Status:** concluída
- **Responsável:** Equipe Front
- **Última atualização:** 2026-11-10
- **Relacionadas:** [BACKEND-001](../../backend/001-foundation/spec.md)

## Objetivo

Disponibilizar a base Vue para o professor navegar pelas áreas do sistema e consultar provas com estados de rede claros. O shell, as rotas, o cliente tipado e a listagem integrada estão implementados e executados por Docker Compose.

## Problema

O sistema precisava de shell, rotas, cliente HTTP e contratos tipados para estabelecer integração e aparência consistentes antes dos fluxos completos.

## Escopo

Vue 3, TypeScript, Vite, Vue Router, Tailwind, TanStack Vue Query, cliente fetch e tipos OpenAPI. Shell responsivo, listagem real de provas e páginas informativas para funcionalidades futuras.

## Fora de escopo

Formulário de gabarito, publicação pela interface, upload interativo, triagem, revisão, resultados calculados, autenticação, Pinia sem necessidade concreta, dashboard com dados simulados e modelos de IA.

## Requisitos

- **REQ-001:** Manter código em `front/`, TypeScript e Composition API com `<script setup lang="ts">`, seguindo [CODING.md](../CODING.md). Separar componentes de apresentação, páginas, cliente de API e composables; funções puras usam `function`, contratos de objetos preferem `interface` e conjuntos de valores usam `as const`.
- **REQ-002:** Disponibilizar shell com navegação para Provas, Novo Gabarito, Upload/Triagem, Revisão Manual e Resultados, com rotas e títulos definidos abaixo.
- **REQ-003:** Aplicar [DESIGN.md](../DESIGN.md), com tokens, navegação preta, superfícies claras e azul como único destaque; resolver os limites responsivos conforme esta spec.
- **REQ-004:** Permitir navegação por teclado, foco visível, salto para conteúdo, menu móvel acessível e comunicação de estados sem depender de cor.
- **REQ-005:** Gerar tipos do OpenAPI do backend e concentrar transporte, timeout, cancelamento e normalização de erros em cliente HTTP reutilizável. Não duplicar manualmente DTOs do servidor.
- **REQ-006:** Usar Vue Query como única fonte de estado de servidor, com chaves por recurso/parâmetros, sem duplicação em stores e sem retry automático de mutações.
- **REQ-007:** Integrar `/provas` à listagem real, com paginação e estados de carregamento, vazio, sucesso, erro e nova tentativa; resultados obsoletos não substituem a consulta atual.
- **REQ-008:** Carregar rotas dinamicamente, oferecer fallback útil, indicador global discreto de rede e não bloquear conteúdo disponível durante atualização.
- **REQ-009:** Verificar comportamentos automatizáveis com TDD, integração de contratos, acessibilidade, responsividade e ferramentas pertinentes; documentar limites das medições.
- **REQ-010:** Instalar dependências, gerar contratos, executar desenvolvimento, testes, lint, typecheck, build e Playwright em containers Compose. Não instalar runtimes no host; publicar front/API somente em `127.0.0.1`. E2E usa proxy Vite para backend pela rede Compose.

## Contratos e interfaces

### Organização e navegação

Separar `app` (bootstrap/providers), `router`, `pages`, `components`, `api` (transporte e tipos gerados) e `composables` (consultas reutilizáveis). Nomes de diretórios em minúsculas e hífens. Não criar classes de aplicação. Estado do menu é local; Pinia, VueUse, Headless UI e Element Plus só entram quando houver necessidade concreta, sem instalar bibliotecas antecipadamente nem duplicar interações.

| Rota | Título / conteúdo |
| --- | --- |
| `/` | Redireciona para `/provas` |
| `/provas` | Provas: lista de título, quantidade de questões e status textual Rascunho/Publicada |
| `/provas/novo` | Novo Gabarito: informa que a criação estará disponível em entrega futura |
| `/upload` | Upload/Triagem: explica o futuro envio e a avaliação de fotos |
| `/revisao` | Revisão Manual: explica a futura conferência de marcações incertas |
| `/resultados` | Resultados: explica a futura consulta de correções |
| Demais caminhos | Página não encontrada, com link para Provas |

Quatro páginas futuras mostram título, propósito e texto “Funcionalidade prevista para uma próxima entrega”, sem controles que simulem operações. Provas não têm link para detalhe ainda inexistente. Item ativo usa `aria-current="page"`; Novo Gabarito não ativa simultaneamente Provas. Título do documento: `<título> | GabaritAI`. História HTML5 requer fallback do servidor do front para acesso direto, sem interceptar `/api`.

### Shell e sistema visual

Usar header/nav, main com um h1 e conteúdo em português brasileiro. Marca textual GabaritAI, sem imagens decorativas. Global nav usa `{component.global-nav}` e altura base de 44px; faixa preta permanece por trás do menu móvel expandido. Conteúdo limitado a 1440px, margens laterais de `{spacing.lg}` e superfícies `{colors.canvas}`/`{colors.canvas-parchment}`. Área introdutória e lista usam superfícies distintas, sem reproduzir seções promocionais sem função.

Corpo: `{typography.body}`, 17px, peso 400, entrelinha 1.47. Títulos: `{typography.display-lg}`, peso 600, 40px acima de 640px, 34px entre 420–640px e 28px até 419px. Fonte `system-ui, -apple-system, BlinkMacSystemFont, sans-serif`, sem download obrigatório de SF Pro. Converter tokens do guia em variáveis/utilitários; não espalhar hexadecimais no código.

Botões de ação seguem `{component.button-primary}`, cápsula, foco com `{colors.primary-focus}` e outline de 2px, estado pressionado `scale(0.95)` respeitando preferência de movimento reduzido. Em superfície escura, links usam `{colors.primary-on-dark}`. Sem segunda cor de destaque, gradientes, sombras em chrome ou peso 500. Containers de utilidade podem usar `{rounded.lg}`, borda `{colors.hairline}` e padding `{spacing.lg}`; espaçamentos usam a escala do guia.

Até 833px: marca e botão de menu; de 834px em diante: links expandidos. Esta decisão segue a tabela e os alvos móveis do DESIGN.md e resolve a divergência com a frase “834px e abaixo”. Não usar breakpoints padrão do Tailwind sem ajuste. Verificar também 419/420, 640/641, 1068/1069 e 1440/1441px; não introduzir breakpoint extra sem comportamento concreto. Menu é disclosure em fluxo, sem modal: `aria-expanded`, `aria-controls`, Escape fecha e retorna foco ao botão; seleção de rota fecha. Alvos móveis mínimos 44 × 44px, sem rolagem horizontal a 320px.

Link “Pular para o conteúdo” aparece ao receber foco. Navegação de rota posiciona foco no h1/main; mudanças de dados não roubam foco. Spinner/ícone decorativo é oculto de leitores de tela. Status de rede usa região polite; falha inicial usa alerta com texto útil e botão “Tentar novamente”. Erros usam texto, ícone e tokens neutros existentes, sem inventar vermelho ou comunicar apenas por cor.

### API e estado de servidor

O contrato canônico, incluindo DTOs, enums, paginação, URLs e envelope de erro, está em [BACKEND-001 — Contratos e interfaces](../../backend/001-foundation/spec.md#contratos-e-interfaces). Não manter cópia divergente nesta área. Gerar arquivo de tipos com `openapi-typescript` a partir de snapshot reproduzível do OpenAPI do backend, sem depender de servidor remoto. Versionar snapshot/tipos gerados e verificar regeneração sem diff; não editar os tipos gerados manualmente.

Configurar `VITE_API_BASE_URL` para `http://127.0.0.1:8000/api/v1` no ambiente local; nunca incluir segredo em variável Vite. Resolver `image_url` relativo à origem da API, evitando duplicar `/api/v1` ou usar por engano a origem do front. Cliente distingue resposta JSON, 204 sem corpo e binário; não define Content-Type manualmente para FormData.

Fetch central recebe sinal de cancelamento, combina-o ao deadline de 30s e libera timer/listeners em todos os caminhos. Verifica status HTTP antes de retornar dados. União discriminada de erro: `http`, `network`, `timeout`, `cancelled`, `invalid-response`, com mensagem local segura, status/request ID opcionais e detalhes de campo quando disponíveis. Validar minimamente o envelope de erro recebido; corpo inválido não deve quebrar tratamento nem expor HTML/rastros. Cancelamento de navegação não gera alerta.

Consultas de provas usam chave `['exams', {limit, offset}]`, com limit 20 e offset começando em 0; queryFn encaminha AbortSignal ao fetch. Configurar `retry: false`, `staleTime: 30000` e `refetchOnWindowFocus: false` nesta fundação; nova tentativa é explícita. Não manter dados da página anterior como se fossem os atuais. Cache por chave e cancelamento impedem que resposta de parâmetro antigo substitua a página corrente.

Mutations futuras também terão `retry: false`, bloqueio de envio enquanto pendentes e invalidação explícita das consultas afetadas; nenhum formulário de mutação é implementado nesta entrega. Upload repetido cria outra submissão no contrato backend; falha de resposta não autoriza reenvio silencioso.

### Listagem e carregamento

- Carregamento inicial: texto “Carregando provas”, área com `aria-busy` e espaço reservado para evitar deslocamentos desnecessários.
- Vazio: “Nenhuma prova cadastrada”; link Novo Gabarito leva à página informativa, sem prometer formulário disponível.
- Sucesso: lista semântica, títulos escapados por interpolação Vue, total e controles Anterior/Próxima, desabilitados nos limites ou durante troca de página. Não exibir identificador de aluno nesta lista.
- Erro inicial: mensagem útil e Tentar novamente; recursos inexistentes/validação não sofrem loop de retry.
- Atualização da mesma página: manter dados disponíveis; falha de atualização mostra aviso com nova tentativa sem apagar a lista.
- Indicador global usa contagem de queries/mutations ativas; é discreto, acessível e não cobre a tela. Não confundir importação dinâmica de rota com fallback automático de Suspense; tratar falha de carregamento de módulo com mensagem e opção de recarregar.

## Critérios de aceite

- **AC-001:** Todos os caminhos, redirecionamento, títulos, estado ativo e página 404 funcionam por navegação e acesso direto; páginas futuras não simulam ações.
- **AC-002:** Shell segue tokens sem cores extras, sombras ou gradientes; em 320, 419, 420, 640, 641, 833, 834, 1068, 1069, 1440 e 1441px não há perda de conteúdo ou sobreposição. Menu muda exatamente entre 833 e 834px.
- **AC-003:** Teclado alcança menu, links, paginação e nova tentativa; Escape/foco, salto para conteúdo, rótulos, alvos móveis e anúncios de erro são verificados.
- **AC-004:** Tipos regenerados do OpenAPI não produzem diff, o typecheck detecta DTO incompatível e URLs de imagem resolvem para o backend.
- **AC-005:** Testes de cliente cobrem HTTP, erro não JSON, rede, timeout de 30s com relógio controlado e cancelamento; não há timer/listener pendente nem retry de mutação.
- **AC-006:** Listagem demonstra carregamento, vazio, sucesso, erro inicial, nova tentativa, limites de paginação, falha de atualização e resposta fora de ordem sem exibir dados obsoletos.
- **AC-007:** Rotas geram chunks dinâmicos; indicador de rede não bloqueia conteúdo nem rouba foco e falha de módulo tem recuperação visível.
- **AC-008:** Registrar TDD nos comportamentos e resultados de Vitest/Vue Test Utils, vue-tsc, ESLint, build Vite e um fluxo Playwright integrado de navegação/listagem. Inspecionar chunks e medir carregamento com Lighthouse ou WebPageTest, registrando ambiente, rota, métricas disponíveis e limitações, sem alegar ganho sem comparação.
- **AC-009:** `docker compose config` e build passam; npm ci, Vitest, vue-tsc, ESLint, Vite, geração OpenAPI e Playwright executam em containers. Projeto E2E tem volumes nomeados separados e a rota de listagem alcança API via proxy de serviço, sem depender do loopback do container.

## Dependências

- [BACKEND-001](../../backend/001-foundation/spec.md): contrato OpenAPI para tipos e API real para validação integrada; [tarefas do backend](../../backend/001-foundation/tasks.md).
- Docker Desktop com engine Linux e Docker Compose v2; Vue 3, TypeScript, Vite, Vue Router, Tailwind, TanStack Vue Query e openapi-typescript, travados em `package-lock.json`.
- Vitest, Vue Test Utils, vue-tsc, ESLint, Vite, Playwright e Lighthouse são executados em containers Docker; comandos, resultados e limitações estão em [README](../../../README.md) e [tarefas](tasks.md).
- [Tarefas do front](tasks.md).

## Dúvidas pendentes

Nenhuma para esta fundação. Fluxos funcionais completos e autorização dependem de specs futuras.

## Evolução na Spec 02

A Spec 01 registra a entrega de fundação. O comportamento planejado para gestão de provas e gabarito está na [Spec 02](../002-exam-management/spec.md#contratos-e-interfaces).
