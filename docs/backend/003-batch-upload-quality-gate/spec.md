# Upload em Lote e Quality Gate de Imagens

- **ID:** BACKEND-003
- **Status:** concluída
- **Responsável:** Backend
- **Última atualização:** 2026-11-11
- **Relacionadas:** [BACKEND-001](../001-foundation/spec.md) · [BACKEND-002](../002-exam-management/spec.md) · [FRONT-003](../../front/003-batch-upload-quality-gate/spec.md)

## Objetivo

Receber fotos de alunos em lote para uma prova publicada, persistir as imagens válidas e classificá-las antes da futura correção.

## Problema

O upload unitário da fundação deixa a submissão pendente. O professor precisa enviar várias fotos e corrigir as que apresentam problemas sem repetir o envio das fotos já salvas.

## Escopo

- Envio em lote, validação técnica, armazenamento privado, triagem simulada, substituição e exclusão de submissões reprovadas.

## Fora de escopo

- Inferência, avaliação real da qualidade, cálculo de nota, cadastro de alunos, autenticação e publicação externa.

## Requisitos

- **REQ-001** — Receber de 1 a 20 fotos para uma prova `PUBLISHED`, com um identificador informado pelo professor por foto. Aplicar trim e aceitar de 1 a 200 caracteres no identificador. Reutilizar as regras de validação da fundação para JPEG e PNG estáticos decodificáveis, MIME compatível, até 10 MiB e 25 MP por foto. Limitar a soma das imagens a 50 MiB e interromper a leitura do corpo ao exceder 51 MiB, incluindo a margem para metadados multipart.
- **REQ-002** — Reportar falhas técnicas por índice e persistir as demais fotos, incluindo as reprovadas pelo gate. Processar as imagens sequencialmente e gravar as submissões válidas na mesma transação SQLite. Compensar os arquivos novos se uma falha operacional do gate, storage ou banco interromper o lote antes do commit. Validar o estado da prova novamente na transação.
- **REQ-003** — Injetar `StubImageQualityGate` no serviço de aplicação através de `IImageQualityGate`, reutilizando a assinatura `QualityGateService.evaluate(ImageInput) -> QualityGateResult` e o validador de saída da fundação. Acrescentar o nome original como metadado opcional de `ImageInput`. No nome-base, sem extensão e ignorando caixa, reconhecer `[bad_angle]`, `[too_dark]`, `[cropped]` e `[damaged_or_blurry]`. Retornar os motivos únicos nessa ordem. Sem marcador, retornar `APPROVED` e motivos vazios. Persistir status e motivos com `PENDING_AI` e sem respostas. Somente `APPROVED` poderá seguir para inferência futura.
- **REQ-004** — Permitir substituir ou excluir somente submissões `REJECTED` com `PENDING_AI` e sem respostas. Na substituição, validar e reavaliar a nova foto, gravar com chave nova e preservar ID, prova, aluno e data de criação. Revalidar elegibilidade e chave anterior na transação de escrita. Em conflito ou rollback, remover o arquivo novo. Na substituição e na exclusão, remover a imagem anterior após o commit. Registrar falhas de limpeza pela chave opaca e seguir a reconciliação offline da fundação.
- **REQ-005** — Preservar o POST unitário com resultado inicial `PENDING` e a consulta dos registros existentes. Reutilizar a tabela `submissions` sem migração. Servir as imagens pelo endpoint existente, com storage privado, loopback e CORS restrito às origens locais. Acrescentar `PATCH` e `DELETE` aos métodos permitidos. Omitir dos logs os identificadores dos alunos, nomes dos arquivos e conteúdo das imagens.

## Contratos e interfaces

Usar o prefixo `/api/v1`, os DTOs de submissão e o envelope de erros da [fundação](../001-foundation/spec.md#contratos-e-interfaces).

| Método e rota | Entrada | Resposta |
| --- | --- | --- |
| `POST /exams/{id}/submissions/batch` | Multipart com partes repetidas `images` e `student_identifiers`, pareadas por posição. | `200` com `{items, errors}` para lote estruturalmente válido, inclusive se todas as fotos falharem na validação técnica. |
| `PATCH /submissions/{id}/replace-image` | Multipart com uma parte `image`. | `200 SubmissionDetail` após reavaliar a imagem, inclusive quando continuar reprovada. |
| `DELETE /submissions/{id}` | UUID da submissão, sem corpo. | `204` após excluir o registro. |

No lote, cada entrada aparece uma vez. `items` contém `{index, submission: SubmissionSummary}` e `errors` contém `{index, code, message}`. O índice começa em zero e cada lista preserva a ordem relativa do envio. Falhas individuais de imagem ou identificador usam os códigos da fundação. Um arquivo acima do limite individual volta em `errors` quando a requisição respeita os limites globais.

Requisições com contagem inválida ou listas desalinhadas retornam `422 VALIDATION_ERROR`. Multipart incompatível retorna `415 UNSUPPORTED_MEDIA_TYPE`. Excesso global retorna `413 UPLOAD_TOO_LARGE`. Prova ou submissão inexistente retorna `404 NOT_FOUND`. Prova em rascunho, submissão inelegível ou alteração concorrente da chave anterior retorna `409 STATE_CONFLICT`. Falha operacional do gate ou dependência indisponível usa `503 DEPENDENCY_UNAVAILABLE`.

A listagem existente mantém paginação e ordenação. `image_url` continua apontando para a rota de imagem da submissão. O lote segue a política de reenvio explícito da fundação. Após falha de resposta com resultado incerto, consultar a lista antes de repetir o envio, pois o mesmo lote pode criar novas submissões.

## Critérios de aceite

- **AC-001** — Em um lote com foto aprovada, reprovada e inválida, persistir duas submissões e retornar o erro no índice correto. As imagens retornadas são acessíveis e permanecem disponíveis após reinício. Se todas falharem tecnicamente, retornar `items` vazio.
- **AC-002** — Validar publicação, pareamento, identificadores, conteúdo e os limites individual e global. Confirmar ausência de gravações em falha estrutural, falha operacional ou rollback.
- **AC-003** — Exercitar aprovação padrão, os quatro motivos isolados, combinação, ordem, deduplicação e resultado inválido do adaptador.
- **AC-004** — Substituir foto reprovada por aprovada ou reprovada com novos motivos. Foto inválida ou conflito mantém a imagem vigente. Excluir uma reprovada e confirmar `404` na consulta posterior. Cobrir operações concorrentes e falha de limpeza.
- **AC-005** — Confirmar a compatibilidade do upload unitário, da listagem, da rota de imagem e dos registros `PENDING`. Verificar preflight CORS e reprodutibilidade do snapshot OpenAPI.

## Dependências

- [Fundação](../001-foundation/spec.md) · [Gestão de provas](../002-exam-management/spec.md) · [Comandos Compose](../../../README.md) · [Tarefas](tasks.md).

## Dúvidas pendentes

Nenhuma.
