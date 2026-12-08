# Histórico — Pipeline inicial de Correção e Revisão Manual

- **ID:** BACKEND-004
- **Status:** substituída pela entrega concluída BACKEND-007
- **Responsável:** Backend
- **Última atualização:** 2026-11-11
- **Relacionadas:** [BACKEND-001](../001-foundation/spec.md) · [BACKEND-002](../002-exam-management/spec.md) · [BACKEND-003](../003-batch-upload-quality-gate/spec.md) · [FRONT-004](../../front/004-grading-review/spec.md)

> Esta spec registra a etapa inicial com `StubGradingEngine`. A inferência de produção usa os pesos YOLO selecionados e o worker real descritos em [BACKEND-007](../007-production-yolo-grading/spec.md); nenhum stub de inferência é usado no caminho de produção.

## Objetivo

Corrigir submissões aprovadas com um motor simulado, preservar as leituras e consolidar a nota de cada submissão assim que todas as suas respostas forem decididas.

## Problema

O Quality Gate separa as fotos elegíveis, mas ainda não há processamento de respostas, fila de revisão ou nota consolidada.

## Escopo

- Motor Stub, correção síncrona em lote, fila de revisão por prova, resolução por questão e persistência da nota final.

## Fora de escopo

- Inferência sobre os pixels da foto, treinamento, processamento assíncrono, reabertura de decisões, anulação global do gabarito e tela de resultados.

## Requisitos

- **REQ-001** — Definir `IGradingEngine` como protocolo Python tipado e implementar `StubGradingEngine`. O contrato recebe o ID da submissão e as questões do gabarito publicado, cada uma com número, quantidade de opções e letra correta. Retorna uma leitura por questão com número, letra lida, confiança e motivo quando houver incerteza. O adaptador independe de HTTP e persistência.
- **REQ-002** — O `GradingEngineService` carrega o gabarito, seleciona as submissões com `APPROVED` e `PENDING_AI`, valida todas as leituras e compara as alternativas confiáveis com o gabarito. Deriva `is_uncertain` de confiança estritamente menor que `0.70`. Leituras pendentes têm `is_correct=null`. Rejeitar saídas com questões ausentes, extras ou repetidas, letras fora da faixa, confiança fora de `[0, 1]` ou motivo incompatível com a incerteza.
- **REQ-003** — Processar o lote de uma prova publicada em uma única transação. Serializar a seleção e as gravações com o mecanismo existente de escrita do SQLite. Manter uma resposta por par submissão–questão. Em falha, reverter o lote inteiro. Uma nova chamada processa apenas elegíveis no momento da seleção. Submissões que tenham incertezas ficam em `NEEDS_REVIEW`, com nota nula. As demais ficam em `GRADED`, com nota final.
- **REQ-004** — Listar as respostas da prova com `is_uncertain=true` e `manual_override=null`, agrupadas por submissão. Ordenar os grupos pela menor confiança pendente, data de criação ascendente e ID ascendente. Ordenar as questões do grupo por confiança crescente e número ascendente. As contagens correspondem à fila completa.
- **REQ-005** — Resolver apenas respostas originalmente incertas. Registrar a decisão em `manual_override`, preservar a leitura e seus metadados e recalcular `is_correct`. Gravar a decisão e, quando for a última pendência da submissão, mudar seu estado para `GRADED` e consolidar a nota na mesma transação. Serializar a leitura e a atualização para evitar sobrescrita ou consolidação concorrente incorreta.
- **REQ-006** — Ampliar `manual_override` para acomodar `ANNULLED` e adicionar `final_grade` decimal anulável em `submissions`, com escala de duas casas e faixa de 0 a 10. Expor `final_grade` como número ou `null` em `SubmissionSummary` e `SubmissionDetail`. Preservar dados, restrições e estados anteriores na migração. Registros legados começam com nota nula, sem recálculo retroativo.
- **REQ-007** — Reusar o envelope de erros, o acesso em loopback e a rota de imagem da Fundação. Registrar apenas IDs técnicos, duração e contexto operacional no diagnóstico.

## Contratos e interfaces

As rotas abaixo usam o prefixo `/api/v1`. Os identificadores de prova e submissão são UUIDs, e `questionNumber` é inteiro positivo.

| Método e rota | Entrada | Resposta |
| --- | --- | --- |
| `POST /exams/{id}/grade-batch` | Sem corpo. | `200` com `processed_count`, `graded_count` e `needs_review_count` da execução, mais `pending_submission_count` e `pending_question_count` da prova após o lote. Sem elegíveis, os três primeiros são zero. |
| `GET /exams/{id}/review-queue` | Sem corpo. | `200` com `pending_submission_count`, `pending_question_count` e `items`. Sem pendências, ambos os contadores são zero e `items=[]`. |
| `PATCH /submissions/{submissionId}/answers/{questionNumber}/resolve` | JSON `{"decision":"A"}`. A decisão aceita uma letra maiúscula válida para a questão, `BLANK` ou `ANNULLED`. | `200 SubmissionDetail` atualizado. A mesma decisão repetida retorna o estado vigente, inclusive após o fechamento. Outra decisão para uma resposta já resolvida retorna `409`. |

Cada item da fila contém `submission_id`, `student_identifier`, `image_url` e `questions`. Cada questão contém `question_number`, `valid_options` (lista de letras em ordem alfabética, limitada pelo `options_count` da questão), `read_option`, `confidence` e `uncertainty_reason`. A URL reaproveita `/api/v1/submissions/{id}/image`.

Usar `404 NOT_FOUND` para prova, submissão ou resposta inexistente, `422 VALIDATION_ERROR` para entrada ou decisão inválida e `409 STATE_CONFLICT` para prova em rascunho nas operações por prova, tentativa de resolver leitura originalmente confiável ou alteração de decisão gravada. Usar `503 DEPENDENCY_UNAVAILABLE` para indisponibilidade operacional ou retorno inválido do motor no lote.

### Simulação reproduzível

Somar o valor hexadecimal do último byte do UUID da submissão ao número da questão e tomar o resto por 10. Aplicar a tabela. A próxima letra válida é a seguinte no alfabeto, voltando a A após a última alternativa disponível.

| Resto | Hipótese | Confiança | Motivo |
| --- | --- | --- | --- |
| 0 | Letra do gabarito | 0.45 | Dupla marcação detectada |
| 1 | Próxima letra válida | 0.60 | Marcação muito fraca/rasura |
| 2 | Próxima letra válida | 0.90 | Nulo |
| 3–9 | Letra do gabarito | 0.95 | Nulo |

Para uma submissão com UUID terminado em `00` e questões A–D com gabarito B, as questões 1, 2, 3 e 10 geram respectivamente C com rasura, C incorreta com alta confiança, B correta com alta confiança e B com dupla marcação. A hipótese incerta só recebe classificação após a decisão humana.

### Consolidação

A alternativa efetiva de uma resposta é a decisão manual quando presente ou a leitura confiável. Uma letra igual à do gabarito define `is_correct=true`. Letra divergente, `BLANK` e `ANNULLED` definem `is_correct=false`. Cada acerto vale um ponto. Calcular `final_grade = 10 × acertos / total_questions` com aritmética decimal e arredondamento de duas casas, metade para cima. Todas as questões entram no denominador, inclusive as respostas em branco e anuladas.

## Critérios de aceite

- **AC-001** — Cobrir as quatro leituras do exemplo e as opções customizadas. Confirmar que 0.69 entra na fila, 0.70 é confiável e leituras inválidas provocam rollback integral.
- **AC-002** — Em lote misto, processar apenas aprovadas pendentes, conferir os cinco contadores e preservar as demais. Repetir e executar chamadas concorrentes sem duplicar respostas ou alterar decisões. Verificar rollback em falha intermediária.
- **AC-003** — Conferir fila vazia, agrupamento, ordenação com empates, contagem sem respostas já resolvidas e acesso à imagem existente.
- **AC-004** — Resolver com letra válida, `BLANK` e `ANNULLED`, verificar `is_correct` e rejeitar letra fora das opções da questão. Resolver simultaneamente as últimas pendências e confirmar que a nota é consolidada uma vez, mesmo quando outra submissão da prova continua pendente. Verificar reenvio idêntico, conflito de decisão e nota arredondada.
- **AC-005** — Migrar banco com dados da Spec 03, confirmar integridade e persistência após reinício, verificar erros e preflight CORS e obter duas exportações OpenAPI idênticas.

## Dependências

- [Tarefas](tasks.md) · [Comandos Compose, backup e restauração](../../../README.md).

## Dúvidas pendentes

Nenhuma.
