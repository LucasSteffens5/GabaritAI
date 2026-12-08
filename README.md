# GabaritAI

Aplicação local para gestão de provas de múltipla escolha, leitura de respostas com YOLO26, revisão manual e publicação de notas. Front, backend, worker e inferência são executados em Docker Compose. Os pesos privados ficam fora do repositório e são montados em somente leitura.

## Requisitos

- Docker Desktop com engine Linux e Docker Compose v2.
- PowerShell no Windows para os comandos abaixo. Não instale Python, Node.js, npm ou uv no computador para trabalhar neste projeto.

## Treinamento de modelos

O treinamento local usa Docker Compose e não requer Python no Windows. Consulte [MLOps — treinamento Colab e GPU local](mlops/README.md) para pré-requisitos, retomada e persistência.

## Iniciar front e backend

O motor de correção carrega os dois checkpoints YOLO26m selecionados em `2026-12-08`. Copie [`.env.example`](.env.example) para `.env` e confirme que `YOLO_WEIGHTS_DIR` aponta para o diretório dos pesos. Ele precisa conter `stage1/weights/best.pt` e `stage2/weights/best.pt`. Os arquivos são montados como somente leitura e permanecem fora do Git. Por padrão, o serviço usa CPU. Em uma máquina com Docker configurado para GPU NVIDIA, use `compose.gpu.yaml` nos comandos `build` e `up` para habilitar CUDA.

Além dos pesos YOLO, o serviço carrega `PaddlePaddle/latin_PP-OCRv5_mobile_rec` na revisão fixada em [MLOPS-003](docs/mlops/003-production-inference/spec.md). O build baixa esse artefato do Hugging Face; o reconhecedor roda em CPU. Quando as caixas YOLO permitem uma associação segura, o OCR lê a letra no começo da alternativa. Se a associação não for segura, a análise de imagem usa as linhas YOLO disponíveis como referência, valida a sequência de rótulos com OCR e compara a tinta entre alternativas. O fallback também funciona sem caixas YOLO utilizáveis. Falta de marca, múltiplas marcas, rótulo ilegível ou corte mantém a questão para revisão sem inventar uma resposta. A inferência não recebe o gabarito e toda sugestão precisa de confirmação humana antes da nota oficial. Não há outro arquivo local para configurar nem é preciso alterar ou retreinar os YOLOs.

Execute na raiz do repositório. Migrações são explícitas; banco e imagens ficam em volume Docker nomeado e sobrevivem à recriação dos containers. O container `inference` carrega os modelos ao iniciar. O preflight falha e `/api/v1/ready` retorna indisponível se os pesos estiverem ausentes ou incompatíveis.

```powershell
docker compose build
docker compose run --rm --no-deps backend uv run alembic upgrade head
docker compose up -d --wait
```

Para habilitar GPU NVIDIA, substitua os dois primeiros comandos de Compose que criam containers pela composição abaixo. Mantenha o arquivo de pesos, banco e uploads no mesmo local:

```powershell
docker compose -f compose.yaml -f compose.gpu.yaml build
docker compose -f compose.yaml -f compose.gpu.yaml run --rm --no-deps backend uv run alembic upgrade head
docker compose -f compose.yaml -f compose.gpu.yaml up -d --wait
```

Abra `http://127.0.0.1:5173`. A API está em `http://127.0.0.1:8000/api/v1`; documentação OpenAPI em `http://127.0.0.1:8000/docs`. As portas publicadas ficam vinculadas exclusivamente a `127.0.0.1`; processos escutam em `0.0.0.0` apenas dentro da rede Compose.

Para corrigir, publique o gabarito, envie uma imagem por aluno e use **Corrigir fotos aprovadas**. O processamento persiste em background, informa o progresso e continua mesmo se a tela for fechada. A revisão mostra a sugestão do detector e a foto original. O professor confirma ou escolhe a alternativa, **Em branco** ou **Anulada** para cada questão. A nota oficial e o espelho aparecem em Resultados após a última decisão. Uma falha no lote preserva os alunos já corrigidos; reenvie a solicitação para processar os alunos que ficaram pendentes.

O contrato e a imagem de inferência usam os hashes reais dos checkpoints selecionados. A avaliação disponível ainda apresenta detecções extras, portanto todas as leituras são sugestões e nenhuma libera uma nota sem decisão do professor. Questões sem sugestão devem ser conferidas na foto e decididas como uma alternativa, **Em branco** ou **Anulada**.

As portas padrão podem estar ocupadas. Defina portas livres antes dos comandos Compose e mantenha os valores durante todo o ciclo do projeto:

```powershell
$env:BACKEND_HOST_PORT = '18000'
$env:FRONT_HOST_PORT = '18001'
```

Com esses valores, abra `http://127.0.0.1:18001`; a API fica em `http://127.0.0.1:18000/api/v1`. O proxy dos testes usa `backend:8000` na rede interna. Para parar sem apagar os dados:

```powershell
docker compose stop
```

Para iniciar novamente, use `docker compose start`. O código-fonte é montado no container para atualização durante desenvolvimento.

## Verificações em containers

Após alterar dependências, reconstrua a imagem e sincronize o volume de pacotes pelo lockfile:

```powershell
docker compose build front
docker compose run --rm --no-deps front npm ci
```

Então execute as verificações:

```powershell
docker compose run --rm --no-deps backend uv run pytest
docker compose run --rm --no-deps backend uv run ruff format --check src tests migrations
docker compose run --rm --no-deps backend uv run ruff check src tests migrations
docker compose run --rm --no-deps backend uv run mypy src/gabaritai
docker compose run --rm --no-deps front npm test
docker compose run --rm --no-deps front npm run typecheck
docker compose run --rm --no-deps front npm run lint
docker compose run --rm --no-deps front npm run build
```

Playwright e Lighthouse usam um projeto Compose, banco e volumes próprios. Migre o banco explicitamente; `--wait` aguarda o healthcheck do Vite e evita iniciar o runner antes de `npm ci` terminar:

```powershell
$env:BACKEND_HOST_PORT = '18000'
$env:FRONT_HOST_PORT = '18001'
docker compose -p gabaritai-e2e run --rm --no-deps backend uv run alembic upgrade head
docker compose -p gabaritai-e2e --profile test up -d --build --wait backend front-e2e
docker compose -p gabaritai-e2e --profile test run --rm --no-deps e2e npm run test:e2e
docker compose -p gabaritai-e2e --profile test run --rm --no-deps lighthouse
docker compose -p gabaritai-e2e stop
```

Não use `down --volumes` nesse projeto: `stop` preserva o volume de teste e não toca os volumes de desenvolvimento. O runner chama a API de `backend:8000` pelo proxy `/api` do Vite. Screenshots e relatórios ficam em `artifacts/playwright/`, ignorado pelo Git.

O Lighthouse usa a página de listagem por padrão. Para medir outra rota, defina `LIGHTHOUSE_URL` antes de executar o serviço. Para medir o editor, crie uma prova no banco E2E e use `http://front-e2e:5174/provas/<id>`.

## Contrato OpenAPI e tipos TypeScript

Exporte o contrato a partir da aplicação FastAPI sem depender de serviço remoto:

```powershell
$frontPath = (Resolve-Path .\front).Path
docker compose run --rm --no-deps --volume "${frontPath}:/contracts" backend uv run python -c "import json; from gabaritai.main import app; open('/contracts/openapi.json', 'w', encoding='utf-8').write(json.dumps(app.openapi(), indent=2))"
docker compose run --rm --no-deps front npm run openapi:types
```

Revise `front/openapi.json` e `front/src/api/openapi.ts` junto com a mudança de contrato. A primeira exportação normalizou o snapshot; a segunda exportação e a regeneração dos tipos mantiveram os hashes.

## Backup e restauração

Pare a aplicação para copiar SQLite e imagens como um conjunto. A versão da migração acompanha o arquivo. O backup fica em `backups/`, ignorado pelo Git.

```powershell
docker compose stop
docker compose --profile ops run --rm data-backup
```

O arquivo criado é `backups/gabaritai-backup.zip`. Para restaurar, coloque o backup nesse caminho, pare a aplicação e execute:

```powershell
docker compose stop
docker compose --profile ops run --rm data-restore
```

Depois inicie a aplicação e valide `/api/v1/ready` e a leitura de uma imagem referenciada. Para testar restauração isolada, use um projeto dedicado:

```powershell
docker compose -p gabaritai-restore --profile ops run --rm data-restore
$env:BACKEND_HOST_PORT = '18002'
$env:FRONT_HOST_PORT = '18003'
docker compose -p gabaritai-restore up -d --wait backend
```

Pare o projeto sem remover seus volumes até revisar o resultado. Para investigar arquivos órfãos ou referências ausentes, pare a aplicação, compare as chaves de `submissions.image_key` com os arquivos no storage e revise a lista antes de qualquer exclusão.

## Resultados desta execução

- Backend: pytest **19 passed**; Ruff format/check e mypy aprovados. A migration também valida flags booleanas SQLite em 0/1 e coerência de motivos/status.
- Frontend: Vitest **10 passed**; vue-tsc, ESLint e build Vite aprovados.
- Playwright em Compose: **6 passed**, incluindo API real, navegação por teclado, falha de rota e 11 larguras responsivas.
- Persistência após recriação de container: banco, submissão e imagem responderam com sucesso. Backup restaurado em volume isolado e verificado por API.
- OpenAPI e tipos TypeScript regenerados; hashes estáveis na repetição.
- Lighthouse mobile em `http://front-e2e:5174/provas`: performance 73, accessibility 95, best practices 74, SEO 82; LCP 7,0 s, CLS 0, TBT 180 ms; INP indisponível. Foi medido contra o servidor Vite de desenvolvimento no container, com throttling simulado; não representa uma build de produção.

`npm ci` reportou 6 avisos de severidade moderada em dependências transitivas de desenvolvimento e nenhum aviso alto/crítico. O backend reportou um aviso de depreciação na integração do Starlette TestClient com httpx. Esses avisos não falharam as verificações.

## Resultados da Spec 02 — 2026-11-11

- Backend: pytest **26 passed**; Ruff format/check e mypy aprovados. O teste de migração partiu da revisão `ea69cfdfae2e` em SQLite temporário; completou apenas lacunas dos rascunhos, preservou a questão existente e deixou a prova publicada intacta.
- Frontend: Vitest **18 passed**; typecheck, ESLint e build Vite aprovados. O build gerou chunks dinâmicos de criação (2,42 kB), listagem (3,38 kB) e editor (6,33 kB), antes de gzip.
- Playwright com API e volumes isolados: **7 passed**, cobrindo criação, edição, salvamento, publicação e recarga. O editor foi verificado por teclado, anúncios, alvos de 44 × 44 px e overflow em 320 px e nos breakpoints de 320 a 1441 px.
- Lighthouse no editor (`/provas/<id>`) com Vite em modo de desenvolvimento no Compose e throttling mobile simulado: performance 65, acessibilidade 96, boas práticas 74, SEO 82; LCP 7467 ms, CLS 0, TBT 457 ms e INP indisponível. A medição não representa uma build de produção.
- OpenAPI e tipos TypeScript foram exportados e gerados duas vezes com hashes estáveis. O endpoint de gabarito persiste a matriz inteira, enquanto a migração apenas preenche questões faltantes em provas `DRAFT`.

O backend emitiu um aviso de depreciação de Starlette TestClient/httpx. Não houve falhas nas verificações finais.

## Verificação da integração YOLO — 2026-12-08

- Os dois checkpoints selecionados carregaram no serviço real de inferência em CPU, com hashes SHA256 conferidos contra a spec. O serviço permanece privado na rede Compose e os arquivos são montados somente para leitura.
- Backend: **93 testes passaram**; Ruff format/check em `src` e `tests`, Ruff check e mypy aprovados. Front: **67 testes passaram**; typecheck, lint e build aprovados. Inferência: **44 testes passaram**; a avaliação final reservada do split `test` não foi repetida. Os resultados completos estão registrados em MLOPS-004.
- A foto real deste relato produziu as sugestões B e E na ordem da folha. No fluxo isolado com os modelos reais, o upload e o processamento foram concluídos, a revisão humana foi confirmada e a nota oficial `10,0` só foi publicada após as duas decisões.
- Avaliação rotulada: em `valid`, 9 de 89 questões respondíveis receberam sugestão correta e nenhuma errada (revisão manual de 91,59%; média 1,963 s, p95 5,703 s). No split independente `test`, avaliado uma única vez após congelar a rotina, 10 de 99 receberam sugestão correta e nenhuma errada (revisão manual de 91,15%; média 2,037 s, p95 5,734 s). Métricas por questão, em CPU. A aplicação está pronta para correção assistida com confirmação humana; os pesos atuais deixam a maioria das questões para revisão e não autorizam nota automática sem conferência.
- A aceitação estatística específica do quality gate (BACKEND-006, AC-002/B06-06) segue separada: depende de um conjunto rotulado para qualidade da foto, por prova e sessão. Os números de leitura de alternativas acima não substituem essa avaliação.
- A aceitação independente do quality gate (BACKEND-006, AC-002/B06-06) continua registrada como pendente porque o conjunto rotulado separado por prova e sessão não está disponível. As medições de regressão nas 17 fotos anteriores não substituem esse conjunto independente.

## Configuração e escopo

Os limites de upload, URL do banco, raiz de storage, origens CORS, concorrência do quality gate e portas publicadas são configuráveis por ambiente. `QUALITY_GATE_MAX_CONCURRENCY` usa `1` por padrão e limita as avaliações simultâneas por processo. O uso atual é local e não tem autenticação; mantenha as portas no loopback, conforme a configuração do Compose. A inferência produtiva usa os dois pesos indicados em `YOLO_WEIGHTS_DIR`; pesos e dados privados permanecem fora do Git. Treinamento e inferência são fluxos separados: siga as specs MLOPS-001/002 para treinamento e MLOPS-003 para o serviço de inferência.
