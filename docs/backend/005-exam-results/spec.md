# Painel de Resultados e Espelho de Correção por Aluno

- **ID:** BACKEND-005
- **Status:** concluída
- **Última atualização:** 2026-12-08
- **Responsável:** Backend
- **Última atualização:** 2026-11-11
- **Relacionadas:** [BACKEND-003](../003-batch-upload-quality-gate/spec.md) · [BACKEND-004](../004-grading-review/spec.md) · [FRONT-005](../../front/005-exam-results/spec.md)

## Objetivo

Disponibilizar ao professor os resultados consolidados de uma prova publicada e o espelho de cada submissão a partir dos dados persistidos.

## Problema

A triagem e a revisão já registram decisões e notas, mas não há consulta consolidada da turma nem um espelho que compare a leitura original com a decisão humana e o gabarito.

## Escopo

- Consultas de resumo, listagem paginada e espelho por submissão.

## Fora de escopo

- Gravação de resultados, reprocessamento, migração, exportação de notas e mudanças no motor de correção.

## Requisitos

- **REQ-001** — Consolidar as métricas da prova inteira. Contar todas as submissões persistidas, inclusive as que aguardam processamento. Contar corrigidas por `grading_status=GRADED`, reprovadas por `quality_gate_status=REJECTED` e pendências por submissão com `grading_status=NEEDS_REVIEW`. Calcular média, maior e menor nota apenas sobre notas finais não nulas de submissões `GRADED`, na escala de 0 a 10. Arredondar a média a duas casas decimais, metade para cima.
- **REQ-002** — Listar uma linha por submissão, inclusive quando duas têm o mesmo identificador de aluno. Projetar o status `REJECTED` quando o Quality Gate reprovar a foto; para as demais, listar somente `GRADED` ou `NEEDS_REVIEW`. Aplicar busca e status antes de contar e paginar. Ordenar por data de criação decrescente e, em empate, por ID decrescente.
- **REQ-003** — Montar o espelho a partir do gabarito publicado, cruzando respostas persistidas por número da questão. Preservar a opção lida e a decisão manual. A decisão manual prevalece sobre a leitura; uma leitura incerta sem decisão mantém opção efetiva e acerto nulos. Preservar `BLANK` e `ANNULLED` e a classificação de acerto da Spec 04. Para foto reprovada, retornar a foto, os motivos e o gabarito, com campos de resposta e classificação nulos.
- **REQ-004** — Atender apenas provas publicadas e permitir espelho somente nos três estados da listagem. Consultar os dados sem gravar, reprocessar ou migrar o banco. Preservar os endpoints existentes, o acesso local e o armazenamento privado. Exportar o contrato OpenAPI para geração dos tipos no front.

## Contratos e interfaces

Usar o prefixo `/api/v1` e os UUIDs e o envelope de erro da [Fundação](../001-foundation/spec.md#contratos-e-interfaces).

| Método e rota | Entrada | Resposta |
| --- | --- | --- |
| `GET /exams/{id}/results-summary` | UUID da prova. | `200` com `total_submissions`, `graded_count`, `rejected_count`, `needs_review_count`, `average_grade`, `highest_grade` e `lowest_grade`. Contadores sem registros são zero; sem notas finais, as três estatísticas são `null`. |
| `GET /exams/{id}/results` | `limit` inteiro de 1 a 100 (padrão 20), `offset` inteiro a partir de 0 (padrão 0), `status` opcional (`GRADED`, `NEEDS_REVIEW`, `REJECTED`) e `q` opcional. | `200` com `{items, total, limit, offset}`. `total` representa os resultados após os filtros, antes da paginação. |
| `GET /submissions/{id}/detail` | UUID da submissão. | `200` com os metadados de `SubmissionSummary`, os campos de resultado da listagem e `questions` em ordem crescente de número. |

A busca `q` aceita até 200 caracteres após trim e busca um trecho literal de `student_identifier`, sem distinguir maiúsculas de minúsculas. Valor vazio após trim não aplica filtro.

Cada item da listagem contém `id`, `student_identifier`, `status`, `final_grade`, `correct_count`, `total_questions` e `percentage`. O total segue o gabarito publicado. Para `GRADED`, usar `final_grade` persistida, contar respostas com `is_correct=true` e calcular `percentage = 100 × correct_count / total_questions` com duas casas decimais, metade para cima. Para os demais estados, nota, acertos e percentual são `null`. Uma nota persistida nula permanece nula; zero é uma nota válida.

Cada item de `questions` contém `question_number`, `read_option`, `manual_override`, `effective_option`, `correct_option` e `is_correct` (booleano ou `null`). Questões sem resposta persistida têm os campos de resposta e classificação nulos. A URL relativa `image_url` aponta para `/api/v1/submissions/{id}/image`, sem expor caminhos de armazenamento.

Usar `404 NOT_FOUND` para prova ou submissão ausente, `409 STATE_CONFLICT` para prova em rascunho ou espelho de submissão fora dos três estados listáveis, `422 VALIDATION_ERROR` para entrada inválida e `503 DEPENDENCY_UNAVAILABLE` para dependência indisponível.

## Critérios de aceite

- **AC-001** — Consultar uma prova vazia e um lote misto com notas zero, notas ausentes, fotos reprovadas, submissões em revisão e aguardando processamento. Conferir contagens, escala, arredondamento e isolamento em relação a outra prova.
- **AC-002** — Combinar busca e status e navegar por páginas com empates na data de criação. Conferir busca literal sem distinção de caixa, contagem filtrada, ausência de duplicatas entre páginas e preservação de submissões com o mesmo identificador.
- **AC-003** — Conferir ordem e cobertura das questões em espelhos com acertos, erros, pendência, intervenção com letra, branco, anulação e foto reprovada. Confirmar que leitura original, decisão, gabarito e classificação permanecem distintos.
- **AC-004** — Verificar códigos e envelopes de erro, acesso à rota de imagem e regressão dos contratos existentes. Comparar duas exportações OpenAPI da mesma revisão.

## Dependências

- [BACKEND-003](../003-batch-upload-quality-gate/spec.md) e [BACKEND-004](../004-grading-review/spec.md) · [Tarefas](tasks.md) · [Comandos Compose](../../../README.md).

## Dúvidas pendentes

Nenhuma.
