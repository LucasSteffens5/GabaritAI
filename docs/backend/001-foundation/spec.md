# Spec 01 — Fundação, Banco de Dados e Arquitetura Base

- **ID:** BACKEND-001
- **Status:** concluída
- **Responsável:** Equipe Backend
- **Última atualização:** 2026-11-10
- **Relacionadas:** [FRONT-001](../../front/001-foundation/spec.md)

## Objetivo

Disponibilizar a base persistente e os contratos HTTP de um protótipo local de correção de provas por fotos, operado por um professor. A aplicação FastAPI, o banco SQLite, o storage local e os contratos tipados estão implementados e operados por Docker Compose.

## Problema

O repositório precisava de uma base persistente e de contratos compartilhados para permitir a construção progressiva dos fluxos completos e a integração futura de IA.

## Escopo

- FastAPI, SQLite, SQLAlchemy 2 e migrações Alembic; storage local; API mínima de provas e submissões.
- Contratos tipados substituíveis de Quality Gate e leitura de respostas, sem executá-los.
- Configuração, integridade, recuperação e verificações locais.

## Fora de escopo

Login, multiusuário, implantação pública, PostgreSQL, implementação de bucket, exclusão de registros, filas, workers, modelos de IA, triagem manual, revisão e cálculo de notas expostos por API. Código de modelos pertence a `mlops/` e depende de spec posterior.

## Requisitos

- **REQ-001:** Manter Python tipado em `backend/`, separando transporte/DTOs, aplicação, domínio e infraestrutura. Regras devem ser testáveis sem HTTP; banco, storage e IA devem ter dependências explícitas. Não criar repositórios genéricos.
- **REQ-002:** Persistir as quatro entidades abaixo com migração versionada, constraints e foreign keys habilitadas em cada conexão SQLite. Usar transações para gravações relacionadas.
- **REQ-003:** Criar rascunhos, substituir suas questões atomicamente e publicar somente gabaritos completos. Provas publicadas são imutáveis; publicação repetida é idempotente.
- **REQ-004:** Expor a API, DTOs, paginação e erros definidos nesta spec; gerar OpenAPI como fonte dos tipos do front.
- **REQ-005:** Receber uma foto válida por submissão de prova publicada, preservando os estados iniciais sem fabricar respostas ou avaliações.
- **REQ-006:** Salvar e servir imagens por contrato de storage seguro, compensando falhas entre arquivo e banco.
- **REQ-007:** Definir contratos de IA versionados e substituíveis, sem modelo, aprovação fictícia ou execução automática no upload.
- **REQ-008:** Executar somente em loopback, com configuração por ambiente, CORS restrito, diagnóstico sem dados pessoais e instruções de backup/recuperação.
- **REQ-009:** Usar TDD na implementação de comportamentos automatizáveis e registrar verificações pertinentes, distinguindo falhas, aprovações e itens não executados.
- **REQ-010:** Executar instalação, geração, migrações, testes, lint e typecheck do backend por Docker Compose. O processo escuta em `0.0.0.0` somente dentro da rede de containers; publicação local limita-se a `127.0.0.1`.

## Contratos e interfaces

### Arquitetura e configuração

Routers validam transporte, serviços coordenam transações e domínio valida regras; infraestrutura implementa persistência e storage. Sessões e streams devem ser fechados em sucesso e falha. Operações SQLAlchemy serão síncronas, sem bloquear handlers assíncronos com trabalho pesado.

Configuração no Compose: `DATABASE_URL=sqlite:////data/gabaritai.db`, `STORAGE_ROOT=/data/uploads`, `API_HOST=0.0.0.0`, `API_PORT=8000`, `CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173`, `MAX_UPLOAD_BYTES=10485760`, `MAX_IMAGE_PIXELS=25000000` e `QUALITY_GATE_MAX_CONCURRENCY=1`. O limite controla avaliações de qualidade simultâneas por processo. O bind do servidor ocorre dentro do container e as portas publicadas são `127.0.0.1:8000` e `127.0.0.1:5173`. Dados residem em volume nomeado Docker; nenhum runtime ou dependência Python será instalado/executado no host. Fixar imagens e lockfile.

Sem autenticação nesta versão: banco e imagens são acessíveis ao operador local. Não anunciar acesso público nem configurar bind externo ou CORS curinga. Logs registram request ID, operação, IDs técnicos, duração e erro, sem nome do aluno, foto, payload ou caminho físico.

### Esquema de dados

UUIDs são gerados no servidor e armazenados como texto canônico; timestamps representam UTC e saem em ISO 8601 com `Z`. Todos os campos são obrigatórios e sem default, salvo indicação explícita. Booleanos SQLite devem ser restritos a 0/1. Enums são texto com CHECK. Não haverá exclusão em cascata: FKs usam RESTRICT. Invariantes que dependem de outra linha são validadas pelo serviço dentro da transação.

#### `exams`

| Campo | Tipo / nulabilidade / default | Restrição |
| --- | --- | --- |
| `id` | UUID, PK, gerado | Único |
| `title` | texto | Trim, 1–200 caracteres |
| `total_questions` | inteiro | Maior que zero |
| `default_options_count` | inteiro, default 4 | 2–26 |
| `status` | texto, default `DRAFT` | `DRAFT`, `PUBLISHED` |
| `created_at` | timestamp, agora UTC | Imutável |
| `updated_at` | timestamp, agora UTC | Atualizado em mudança efetiva |

Índice composto `(created_at, id)` para listagem estável.

#### `exam_questions`

| Campo | Tipo / nulabilidade / default | Restrição |
| --- | --- | --- |
| `id` | UUID, PK, gerado | Único |
| `exam_id` | UUID, FK `exams.id` | Obrigatório |
| `question_number` | inteiro | 1 até `total_questions` da prova |
| `options_count` | inteiro | 2–26; entrada omitida usa padrão da prova |
| `answer_key` | texto, nulo permitido, default null | Uma letra maiúscula A–Z pertencente às opções |
| `is_custom_options` | booleano, calculado | `options_count != default_options_count` |

UNIQUE `(exam_id, question_number)` também atende consultas por prova. Publicação exige exatamente os números de 1 até `total_questions` e todos os gabaritos preenchidos. Substituição aceita conjunto parcial ou vazio no rascunho, rejeita duplicatas e recria IDs das questões; retorna conjunto ordenado. Validar tudo antes de substituir e revalidar o estado da prova na transação de escrita.

#### `submissions`

| Campo | Tipo / nulabilidade / default | Restrição |
| --- | --- | --- |
| `id` | UUID, PK, gerado | Único |
| `exam_id` | UUID, FK `exams.id` | Prova publicada |
| `student_identifier` | texto | Trim, 1–200 caracteres; nome ou identificador informado pelo professor |
| `image_key` | texto | Chave relativa opaca gerada pelo servidor, única |
| `quality_gate_status` | texto, default `PENDING` | `PENDING`, `APPROVED`, `REJECTED` |
| `quality_failure_reasons` | JSON array, default `[]` | Valores únicos: `BAD_ANGLE`, `TOO_DARK`, `CROPPED`, `DAMAGED_OR_BLURRY` |
| `grading_status` | texto, default `PENDING_AI` | `PENDING_AI`, `NEEDS_REVIEW`, `GRADED` |
| `created_at` | timestamp, agora UTC | Imutável |
| `updated_at` | timestamp, agora UTC | Atualizado em mudança efetiva |

Índice `(exam_id, created_at, id)`. `REJECTED` exige ao menos um motivo; demais estados exigem `[]`. Apenas `APPROVED` permite inferência futura. Rejeição mantém `PENDING_AI` sem significar trabalho enfileirado. Não há unicidade por aluno: nova tentativa cria outra submissão.

#### `submission_answers`

| Campo | Tipo / nulabilidade / default | Restrição |
| --- | --- | --- |
| `id` | UUID, PK, gerado | Único |
| `submission_id` | UUID, FK `submissions.id` | Obrigatório |
| `question_number` | inteiro | Questão existente na prova da submissão |
| `read_option` | texto, nulo permitido, default null | Uma letra válida da questão; null representa ausência de opção única |
| `confidence` | real, nulo permitido, default null | Finito, 0.0–1.0 |
| `is_uncertain` | booleano, default true | Incerteza é explícita |
| `uncertainty_reason` | texto, nulo permitido, default null | Código não vazio quando incerto; null quando não incerto |
| `manual_override` | texto, nulo permitido, default null | Uma letra válida da questão |
| `is_correct` | booleano, nulo permitido, default null | Null enquanto não determinado |

UNIQUE `(submission_id, question_number)`. A ausência de leitura é representada inicialmente pela ausência de linhas. Linhas futuras ainda não lidas devem usar motivo `NOT_PROCESSED`; códigos adicionais pertencem ao contrato versionado do futuro adaptador. Não presumir limiar de confiança. A opção efetiva será `manual_override` quando presente, senão `read_option`; decisão de correção fica no backend e não será produzida nesta entrega.

### API HTTP

Prefixo `/api/v1`, JSON em snake_case; IDs como strings UUID. Entradas rejeitam campos desconhecidos, incluindo status e campos calculados. Campos obrigatórios não aceitam null. Quantidades são inteiros estritos. Letras devem chegar em maiúsculas; não normalizar alternativas inválidas silenciosamente.

| Método e rota | Entrada | Sucesso |
| --- | --- | --- |
| `GET /health` | Nenhuma | 200 `{"status":"ok"}`; apenas processo |
| `GET /ready` | Nenhuma | 200 `{"status":"ready"}`; banco consultável e storage legível/gravável; 503 em falha |
| `POST /exams` | `ExamCreate` | 201 `ExamDetail`, com `Location`; a matriz completa é definida pela [BACKEND-002](../002-exam-management/spec.md#contratos-e-interfaces) |
| `GET /exams` | `limit`, `offset` | 200 `ExamPage` com `ExamDetail[]`; contrato evoluído na [BACKEND-002](../002-exam-management/spec.md#contratos-e-interfaces) |
| `GET /exams/{id}` | UUID | 200 `ExamDetail` |
| `PUT /exams/{id}/questions` | `QuestionsReplace` | 200 `ExamDetail`; parcial compatível conforme a [BACKEND-002](../002-exam-management/spec.md#contratos-e-interfaces); 409 se publicada |
| `PUT /exams/{id}/answer-key` | `AnswerKeyReplace` | 200 `ExamDetail`; contrato definido na [BACKEND-002](../002-exam-management/spec.md#contratos-e-interfaces) |
| `POST /exams/{id}/publish` | Sem corpo | 200 `ExamDetail`; 422 se incompleta |
| `POST /exams/{id}/submissions` | Multipart: `student_identifier`, `image` | 201 `SubmissionDetail`, com `Location`; 409 se rascunho |
| `GET /exams/{id}/submissions` | `limit`, `offset` | 200 `Page<SubmissionSummary>` |
| `GET /submissions/{id}` | UUID | 200 `SubmissionDetail` |
| `GET /submissions/{id}/image` | UUID | 200 bytes com Content-Type detectado; sem caminho arbitrário |

`limit` padrão 20, intervalo 1–100; `offset` padrão 0, mínimo 0. Envelope: `{items, total, limit, offset}`. Ordenar por `created_at DESC, id DESC`; questões/respostas por número crescente. Lista de submissões de prova inexistente retorna 404; prova existente sem submissões retorna lista vazia.

DTOs:

- `ExamCreate`: `title`, `total_questions`, `default_options_count` opcional (4). A criação da matriz completa está definida na [BACKEND-002](../002-exam-management/spec.md#requisitos).
- `QuestionsReplace`: `{questions: [{question_number, options_count?, answer_key?}]}`; payload parcial aceito conforme a [BACKEND-002](../002-exam-management/spec.md#contratos-e-interfaces).
- `AnswerKeyReplace`: `{questions: [{question_number, options_count, answer_key}]}`; envia a matriz completa, incluindo respostas nulas de rascunho, conforme a [BACKEND-002](../002-exam-management/spec.md#contratos-e-interfaces).
- `QuestionRead`: todos os campos da entidade de questão.
- `ExamSummary`: todos os campos de `exams`; `ExamDetail` acrescenta `questions: QuestionRead[]`.
- `SubmissionSummary`: todos os campos de `submissions`, exceto `image_key`, acrescentando `image_url`. `SubmissionDetail` acrescenta `answers`, com todos os campos de `submission_answers`.
- `image_url`: caminho HTTP relativo à origem da API, `/api/v1/submissions/{id}/image`; nunca caminho físico ou URL enviada pelo cliente.

Exemplos de entradas válidas:

```json
{"title":"Prova sintética","total_questions":2,"default_options_count":4}
```

```json
{"questions":[{"question_number":1,"answer_key":"A"},{"question_number":2,"options_count":26,"answer_key":"Z"}]}
```

Exemplo de `ExamDetail` após criação (201), com matriz inicial conforme a [BACKEND-002](../002-exam-management/spec.md):

```json
{"id":"00000000-0000-4000-8000-000000000001","title":"Prova sintética","total_questions":2,"default_options_count":4,"status":"DRAFT","created_at":"2026-11-10T12:00:00Z","updated_at":"2026-11-10T12:00:00Z","questions":[{"id":"10000000-0000-4000-8000-000000000001","exam_id":"00000000-0000-4000-8000-000000000001","question_number":1,"options_count":4,"answer_key":null,"is_custom_options":false},{"id":"10000000-0000-4000-8000-000000000002","exam_id":"00000000-0000-4000-8000-000000000001","question_number":2,"options_count":4,"answer_key":null,"is_custom_options":false}]}
```

Exemplo de `SubmissionDetail` após upload em prova publicada (201):

```json
{"id":"00000000-0000-4000-8000-000000000002","exam_id":"00000000-0000-4000-8000-000000000001","student_identifier":"ALUNO-SINTETICO-01","image_url":"/api/v1/submissions/00000000-0000-4000-8000-000000000002/image","quality_gate_status":"PENDING","quality_failure_reasons":[],"grading_status":"PENDING_AI","created_at":"2026-11-10T12:05:00Z","updated_at":"2026-11-10T12:05:00Z","answers":[]}
```

### Erros e reenvios

Envelope único, inclusive para validação do framework e falhas inesperadas:

```json
{"code":"VALIDATION_ERROR","message":"Revise os dados enviados.","details":[{"field":"questions.1.answer_key","code":"INVALID_OPTION","message":"A alternativa não pertence à questão."}],"request_id":"00000000-0000-4000-8000-000000000003"}
```

`details` é sempre array de `{field: string | null, code: string, message: string}`; vazio em falhas sem detalhe de campo. Gerar request ID no servidor, devolvendo-o também em `X-Request-ID`. Não ecoar valores de entrada sensíveis.

| HTTP | `code` e cenário de exemplo |
| --- | --- |
| 404 | `NOT_FOUND`: UUID válido sem recurso |
| 409 | `STATE_CONFLICT`: substituir questões de prova publicada ou enviar para rascunho |
| 413 | `UPLOAD_TOO_LARGE`: arquivo acima de 10 MiB |
| 415 | `UNSUPPORTED_IMAGE_TYPE`: conteúdo não JPEG/PNG ou MIME incompatível |
| 422 | `VALIDATION_ERROR`: UUID/campo inválido, imagem corrompida, mais de 25 MP ou publicação incompleta |
| 503 | `DEPENDENCY_UNAVAILABLE`: banco/storage indisponível ou imagem referenciada ausente |
| 500 | `INTERNAL_ERROR`: falha inesperada, mensagem genérica e detalhes vazios |

Aplicar o envelope de exemplo com o código da tabela e mensagem útil correspondente. `Content-Type` da requisição incompatível retorna 415 `UNSUPPORTED_MEDIA_TYPE`. Imagem válida mas escura/inclinada passa na validação técnica e permanece pendente; não simular Quality Gate.

Não há retry automático no servidor. Repetir criação/upload cria novo recurso; nome de aluno não é chave de idempotência. Substituir questões repete o conjunto lógico, podendo recriar IDs. Publicação repetida não altera timestamps. Falha de resposta após commit requer consulta pelo operador antes de decidir reenviar; não prometer deduplicação.

### Storage, recursos e recuperação

Contrato Python tipado `ImageStorage`: `save(stream, content_type) -> StoredImage`, `open(key) -> ContextManager[BinaryIO]`, `delete(key) -> None`. `StoredImage` contém chave opaca e MIME detectado. Exclusão de chave inexistente é idempotente. Nenhum método recebe caminho fornecido pelo usuário; adaptadores futuros de bucket preservam o contrato.

Validar limite de bytes durante leitura em blocos, independentemente de Content-Length. Aceitar uma imagem JPEG/PNG estática decodificável, com dimensões positivas e produto largura × altura até o limite; rejeitar arquivos truncados, animações e bombas de descompressão com 422. Comparar MIME declarado, quando presente, com conteúdo detectado. Nome/extensão não determinam formato. Fechar temporários e decodificador em todos os caminhos.

Gerar chave por UUID e extensão derivada do conteúdo; armazenar fora do front e de diretórios estáticos. Resolver chave abaixo da raiz configurada, rejeitando traversal e links que escapem dela. Servir via identificação da submissão, com `X-Content-Type-Options: nosniff` e `Cache-Control: no-store`. Não expor listagem do diretório.

Fluxo: validar prova/dados e arquivo → salvar arquivo de forma atômica → gravar submissão em transação, revalidando a prova → responder após commit. Se gravação/commit falhar, remover arquivo; se a remoção falhar, registrar chave técnica para recuperação sem mascarar o erro original. Falha antes de salvar não deixa linha. Queda do processo pode deixar órfão: documentar reconciliação offline com a aplicação parada, inventário de chaves referenciadas e arquivos, revisão antes de excluir órfãos e diagnóstico de referências ausentes. Não remover arquivos automaticamente no startup.

Backup local: parar gravações/aplicação, copiar banco e storage como um conjunto, registrar versão da migração e restaurar em diretório isolado para verificar referências. Migrações exigem backup prévio; documentar upgrade e recuperação por restauração, sem prometer downgrade destrutivo seguro. Readiness verifica conexão e cria/remove pequeno arquivo temporário de teste, sem revelar caminhos.

### Fronteira futura de IA

Definir Protocols Python tipados, sem dependência de framework de ML:

- `QualityGateService.evaluate(image: ImageInput) -> QualityGateResult`.
- `AnswerReader.read(image: ImageInput, questions: Sequence[QuestionInput]) -> AnswerReadResult`.

`ImageInput`: bytes, MIME e `contract_version`; sem acesso direto a caminhos externos. `QuestionInput`: número e opções da questão. `QualityGateResult`: versão do contrato, versão do modelo, status `APPROVED|REJECTED`, motivos tipados e parâmetros JSON usados. `AnswerReadResult`: versões, parâmetros e lista de número, opção anulável, confiança finita 0–1, flag e motivo de incerteza. Validar saídas na fronteira e rejeitar duplicatas, números/opções desconhecidos e inconsistências. Não enviar gabarito ao leitor.

Falhas tipadas: serviço não configurado, entrada não suportada, timeout e resultado inválido. Não ligar esses serviços a endpoints nem persistir resultados nesta spec. Ausência de implementação mantém submissões pendentes. Quando a integração real existir, sua spec deve definir pré-processamento, deadline, limiares empiricamente validados, política de revisão e persistência de versões/parâmetros antes de processar dados reais.

## Critérios de aceite

- **AC-001:** Em banco vazio, upgrade cria tabelas/índices/constraints; reconexão preserva registros e mantém FKs; dados inválidos e duplicatas são rejeitados sem gravação parcial.
- **AC-002:** Rascunho aceita conjunto parcial; publicação incompleta falha; conjunto completo incluindo alternativa Z publica; alteração posterior falha e republicação retorna o mesmo estado.
- **AC-003:** Endpoints respeitam DTOs, status, paginação estável, 404 e envelope uniforme; OpenAPI distingue entradas e saídas e descreve erros.
- **AC-004:** Upload válido retorna 201 com URL acessível e estados pendentes, sem respostas; banco e imagem continuam disponíveis após reinício.
- **AC-005:** Testes cobrem bytes no limite e acima, pixels no limite e acima, MIME incompatível, arquivo corrompido, animação e traversal. Rejeição técnica não grava submissão nem Quality Gate fictício.
- **AC-006:** Falhas de disco, transação e compensação são exercitadas; não há linha com imagem nunca salva; órfãos e referências ausentes têm recuperação documentada.
- **AC-007:** Contratos de IA rejeitam confiança não finita/fora do intervalo e alternativas inválidas; nenhum serviço real é chamado e ausência de adaptador não aprova imagens.
- **AC-008:** Health independe do banco; readiness retorna 503 quando banco/storage falham; configuração local, logs, backup e restauração são verificáveis sem expor dados pessoais.
- **AC-009:** Implementação registra red/green/refactor e resultados de pytest, Ruff e mypy; ferramentas ainda inexistentes não são apresentadas como executadas.
- **AC-010:** `docker compose config` e build passam; container backend aplica migração explicitamente a SQLite vazio, atende health/readiness e mantém banco/fotos após recriação do container sem apagar o volume. Comandos operacionais estão no README e testes de integração usam projeto Compose separado.

## Dependências

- Docker Desktop com engine Linux e Docker Compose v2; imagens e versões fixadas no Dockerfile/lockfile.
- FastAPI, SQLAlchemy 2, Alembic, Pillow com limites de recursos e suporte multipart, travados em `uv.lock`.
- pytest, Ruff e mypy são executados em containers Docker; comandos, resultados e limitações estão em [README](../../../README.md) e [tarefas](tasks.md).
- [Tarefas do backend](tasks.md) e [integração do front](../../front/001-foundation/spec.md).

## Dúvidas pendentes

Nenhuma para esta fundação. Login, publicação pública, bucket e execução de IA exigem novas specs, sem ampliar esta entrega.

## Evolução na Spec 02

A Spec 01 registra a entrega de fundação. O comportamento planejado para gestão de provas e gabarito está na [Spec 02](../002-exam-management/spec.md#contratos-e-interfaces).
