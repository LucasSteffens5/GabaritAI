# Correção produtiva com o par de pesos YOLO26

- **ID:** BACKEND-007
- **Status:** concluída
- **Última atualização:** 2026-12-08
- **Relacionadas:** [MLOPS-003](../../mlops/003-production-inference/spec.md) · [FRONT-006](../../front/006-yolo-answer-review/spec.md) · [BACKEND-005](../005-exam-results/spec.md)

O retorno de proveniência por leitura e sua apresentação em casos sem sugestão estão detalhados em [BACKEND-008](../008-image-reading-provenance/spec.md), [MLOPS-004](../../mlops/004-image-answer-fallback/spec.md) e [FRONT-007](../../front/007-reading-feedback/spec.md).

## Objetivo

Processar as fotos aprovadas com os dois checkpoints YOLO26 selecionados, permitir que o professor confirme cada leitura e publicar a nota e o espelho após a revisão de todas as questões.

## Decisões operacionais

- O par selecionado é identificado pelos SHA256 `6438a14414f302641aceca397f88bacb575eef62572c1de9d6f5ebebd8bbea94` (etapa 1, classe `question`, tamanho 1024) e `ba25d01d6ea80d5219987278e2493b49c6fc673640ff71852bcb4a7bcf370c68` (etapa 2, classes `option` e `response`, tamanho 1280).
- A etapa 1 localiza as questões da folha. A etapa 2 analisa separadamente cada recorte. Questões e alternativas precisam corresponder em quantidade e ordem antes de qualquer associação.
- Toda leitura é sugestão sujeita a confirmação. Falta de marca detectada não significa resposta em branco. Uma sugestão ausente, múltipla ou ambígua exige decisão explícita do professor.
- O gabarito permanece exclusivamente no backend e nunca é enviado ao serviço de inferência.
- Cada decisão final usa uma alternativa válida, `BLANK` ou `ANNULLED`. A nota em escala de 0 a 10 é consolidada quando todas as questões daquela submissão foram decididas.
- O serviço de inferência usa somente leitura para os pesos. Pesos ausentes, hashes/classes incompatíveis, falha do worker ou banco indisponível deixam a aplicação sem prontidão e não geram nota.

## Requisitos

- **REQ-001** — Carregar os dois arquivos configurados no serviço privado de inferência, validar o mapa de classes e calcular SHA256 dos arquivos carregados. Registrar os dois hashes em cada leitura persistida.
- **REQ-002** — Receber foto e metadados mínimos das questões. Não receber gabarito, identificador do aluno ou outros dados desnecessários. Limitar o upload a 10 MiB e decodificar a imagem com orientação EXIF aplicada.
- **REQ-003** — Rejeitar associação posicional insegura: quantidade de questões incompatível, caixas sobrepostas, alternativas incompletas ou sobrepostas e marca associável a mais de uma opção. Emitir uma resposta incerta por questão sem deslocar leituras subsequentes.
- **REQ-004** — Criar trabalhos persistidos, impedir trabalhos ativos duplicados para a mesma prova e expor estado, contadores e falha recuperável. O worker processa uma submissão por vez e confirma cada submissão em transação curta.
- **REQ-005** — Após reinício, devolver trabalhos interrompidos à fila. Uma falha preserva submissões confirmadas e permite reprocessar apenas submissões ainda `PENDING_AI`. Atualizações são idempotentes e não criam linhas de resposta duplicadas.
- **REQ-006** — Listar somente respostas que precisam de conferência. Resolver uma resposta apenas uma vez; consolidar a nota na mesma transação da última decisão. `BLANK` e `ANNULLED` contam como incorretas, conforme regra atual.
- **REQ-007** — A prontidão exige banco, storage e serviço de inferência saudável. Falhas retornam o envelope de erro existente, não expõem caminhos locais nem geram nota parcial.
- **REQ-008** — Preservar registros antigos na migração e permitir downgrade/upgrade em SQLite. O worker é um serviço Compose separado, usa o mesmo volume de banco e fotos e não requer runtime Python no host.
- **REQ-009** — Persistir a revisão OCR separadamente do hash do par YOLO. Expor a versão OCR na fila de revisão e no espelho, mantendo-a nula em leituras históricas.

## Contratos

- `POST /api/v1/exams/{exam_id}/grade-batch` responde `202` com o trabalho criado ou já ativo.
- `GET /api/v1/exams/{exam_id}/grading-jobs/{job_id}` informa `QUEUED`, `RUNNING`, `COMPLETED` ou `FAILED`, contadores e mensagem segura de falha.
- `GET /api/v1/exams/{exam_id}/review-queue` fornece sugestões e foto original.
- `PATCH /api/v1/submissions/{submission_id}/answers/{question_number}/resolve` salva a decisão do professor.

## Critérios de aceitação

- **AC-001** — O par de pesos carrega e seu contrato de classes é validado antes de o serviço ficar saudável.
- **AC-002** — Imagem inválida, contagem divergente, marca ausente e marcas múltiplas nunca produzem resposta final automática.
- **AC-003** — O detector não recebe o gabarito e seus pesos não são escritos nem versionados no Git.
- **AC-004** — A fila pode ser consultada enquanto o worker processa; fechar e reabrir a tela não cancela a tarefa.
- **AC-005** — Falha no meio do lote conserva alunos concluídos; retry não duplica respostas.
- **AC-006** — A nota só fica disponível após todas as decisões explícitas; o espelho mostra sugestão, decisão, gabarito e versão dos pesos.
- **AC-007** — Migrações, testes de backend, lint, tipos e fluxo visual passam no Compose.
