# Gestão de Provas e Construtor de Gabarito

- **ID:** BACKEND-002
- **Status:** concluída
- **Responsável:** Backend
- **Última atualização:** 2026-11-11
- **Relacionadas:** [BACKEND-001](../001-foundation/spec.md) · [FRONT-002](../../front/002-exam-management/spec.md)

## Objetivo

Persistir provas de múltipla escolha e seus gabaritos, com quantidade de alternativas configurável por questão e validação antes da publicação.

## Problema

A criação da Spec 01 deixa a matriz vazia e a substituição de questões aceita matrizes parciais. O construtor precisa de todas as posições disponíveis desde a criação, inclusive quando o professor ainda não definiu as respostas.

## Escopo

- Criação, consulta paginada, edição integral do gabarito e publicação.
- Compatibilidade com rascunhos e clientes da Spec 01.

## Fora de escopo

- Alteração do total de questões ou do padrão global após a criação.
- Autenticação, upload, correção automática e MLOps.

## Requisitos

- **REQ-001** — Criar a prova em `DRAFT` e as questões numeradas de 1 até o total na mesma transação. Cada questão começa com a contagem global, `answer_key: null` e `is_custom_options: false`.
- **REQ-002** — Consultar uma prova ou uma página de provas com a matriz completa em ordem numérica. Carregar as questões das provas da página em lote.
- **REQ-003** — Atualizar o gabarito inteiro em uma transação, preservando IDs. Validar o lote antes de gravar e atualizar `updated_at` da prova quando houver mudança. Calcular `is_custom_options` pela diferença entre a contagem efetiva e o padrão global.
- **REQ-004** — Publicar somente quando todas as questões persistidas tiverem uma resposta válida. Impedir alterações nas duas rotas de edição após publicar. Serializar a edição e a publicação no SQLite iniciando a transação de escrita antes de ler o estado da prova. Entre dois salvamentos válidos de um rascunho, prevalece o último lote confirmado.
- **REQ-005** — Preencher por migração apenas as posições faltantes dos rascunhos existentes, com a contagem global e resposta nula, preservando IDs, respostas e overrides existentes. Reutilizar os modelos e as regras de validação da fundação.

## Evolução da Spec 01

- `POST /exams` agora grava a matriz completa de questões na criação atômica; `GET /exams` mantém a paginação e passa a incluir `ExamDetail` com matriz ordenada em cada item.
- `PUT /exams/{id}/answer-key` adiciona substituição integral com IDs estáveis. `PUT /exams/{id}/questions` continua aceitando payload parcial; questões omitidas voltam ao padrão e ficam sem resposta.
- Uma migração preenche somente as lacunas dos rascunhos anteriores. A validação de domínio existente passa a reger as opções e respostas também no novo contrato.

O [front da Spec 02](../../front/002-exam-management/spec.md) implementa este contrato. A Spec 01 continua sendo a referência da fundação, do envelope de erros e do ambiente.

## Contratos e interfaces

Aplicar o prefixo `/api/v1` e o envelope de erros da [Spec 01](../001-foundation/spec.md#contratos-e-interfaces). O protótipo permanece local, com as portas publicadas em loopback.

| Método e rota | Entrada | Resposta |
| --- | --- | --- |
| `POST /exams` | `ExamCreate` com `title` conforme a Spec 01, `total_questions` inteiro positivo e `default_options_count` inteiro de 2 a 26, padrão 4. | `201 ExamDetail` com `Location` apontando para o detalhe. |
| `GET /exams` | `limit` de 1 a 100, padrão 20, e `offset` a partir de 0, padrão 0. | `200` com `items: ExamDetail[]`, `total`, `limit` e `offset`. Preservar ordenação por criação e ID decrescentes. |
| `GET /exams/{id}` | UUID da prova. | `200 ExamDetail`. |
| `PUT /exams/{id}/answer-key` | Objeto `{questions: [...]}` com uma entrada por questão. Cada entrada exige `question_number`, `options_count` e `answer_key`. | `200 ExamDetail` com a matriz persistida. |
| `PUT /exams/{id}/questions` | `QuestionsReplace` da Spec 01, inclusive payload parcial. | `200 ExamDetail`. Questões omitidas voltam ao padrão global e ficam sem resposta. |
| `POST /exams/{id}/publish` | Sem corpo. | `200 ExamDetail` com status `PUBLISHED`. Repetir a publicação preserva os timestamps. |

`ExamDetail` mantém os campos da Spec 01, incluindo `questions: QuestionRead[]` ordenadas por `question_number`. No novo PUT, a ordem do payload é livre. O conjunto de números deve corresponder exatamente a 1 até `total_questions`, sem duplicidades. `options_count` é um inteiro de 2 a 26. `answer_key` aceita `null` ou uma letra ASCII maiúscula entre `A` e a última opção daquela questão. Por exemplo, `E` é inválida com quatro opções e `Z` é válida com 26.

Retornar `404 NOT_FOUND` para UUID válido inexistente, `409 STATE_CONFLICT` ao editar uma prova publicada e `422 VALIDATION_ERROR` para entrada inválida ou publicação incompleta. Quando aplicável, apontar o campo em `details`, por exemplo `questions.0.answer_key`. Um lote rejeitado preserva todo o estado anterior.

## Critérios de aceite

- **AC-001** — Criar uma prova com a matriz completa, `Location` correto e respostas nulas. Uma falha na criação das questões reverte a criação da prova.
- **AC-002** — Lista paginada e detalhe retornam todas as questões na ordem numérica. A migração preenche lacunas em rascunhos vazios e parciais sem perder respostas ou IDs, e a rota legada aceita lote parcial com a semântica documentada.
- **AC-003** — Aceitar os extremos `A–B` e `A–Z`, respostas nulas e retorno ao padrão. Rejeitar `E` com quatro opções, contagens inválidas, números ausentes, duplicados ou fora da prova e confirmar o estado anterior após cada falha.
- **AC-004** — Bloquear a publicação incompleta e edição após publicar. Confirmar publicação repetida sem mudança de timestamp e que salvamento concorrente jamais modifica uma prova já publicada.
- **AC-005** — Verificar o upgrade a partir da Spec 01 em banco isolado, executar as verificações em Compose e confirmar que a segunda exportação OpenAPI produz o mesmo snapshot.

## Dependências

- [Fundação e persistência](../001-foundation/spec.md) · [Comandos do ambiente e exportação](../../../README.md) · [Tarefas](tasks.md).

## Dúvidas pendentes

Nenhuma.
