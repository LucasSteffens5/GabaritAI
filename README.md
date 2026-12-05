# GabaritAI

Protótipo local para correção de provas de múltipla escolha. Front e backend são desenvolvidos, instalados e verificados em Docker Compose. Os fluxos de MLOps são descritos em `docs/mlops/` e podem usar Colab, Docker local com GPU ou ambos, conforme a spec. MLOPS-001 mantém um notebook autossuficiente YOLO26m no Colab; MLOPS-002 oferece uma pipeline compartilhada YOLO26m para Colab e GPU local.

## Requisitos

- Docker Desktop com engine Linux e Docker Compose v2.
- PowerShell no Windows para os comandos abaixo. Não instale Python, Node.js, npm ou uv no computador para trabalhar neste projeto.

## Treinamento de modelos

O treinamento local usa Docker Compose e não requer Python no Windows. Consulte [MLOps — treinamento Colab e GPU local](mlops/README.md) para pré-requisitos, retomada e persistência.

## Iniciar front e backend

Execute na raiz do repositório. Migrações são explícitas; banco e imagens ficam em volume Docker nomeado e sobrevivem à recriação dos containers.

```powershell
docker compose build
docker compose run --rm --no-deps backend uv run alembic upgrade head
docker compose up -d --wait
```

Abra `http://127.0.0.1:5173`. A API está em `http://127.0.0.1:8000/api/v1`; documentação OpenAPI em `http://127.0.0.1:8000/docs`. As portas publicadas ficam vinculadas exclusivamente a `127.0.0.1`; processos escutam em `0.0.0.0` apenas dentro da rede Compose.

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

## Configuração e escopo

Os limites de upload, URL do banco, raiz de storage, origens CORS, concorrência do quality gate e portas publicadas são configuráveis por ambiente. `QUALITY_GATE_MAX_CONCURRENCY` usa `1` por padrão e limita as avaliações simultâneas por processo. O uso padrão é local e não tem autenticação; não publique as portas em interfaces externas. Modelos, dados e pesos não integram esta fundação. O trabalho de MLOps é executado sempre no Google Colab.
