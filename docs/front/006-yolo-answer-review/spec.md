# Sugestões YOLO, revisão e fechamento da nota

- **ID:** FRONT-006
- **Status:** concluída
- **Última atualização:** 2026-12-08
- **Relacionadas:** [BACKEND-007](../../backend/007-production-yolo-grading/spec.md) · [FRONT-005](../005-exam-results/spec.md)

## Objetivo

Usar os checkpoints reais para sugerir leituras, acompanhar o processamento do lote e permitir que o professor confirme cada questão antes da publicação da nota.

## Requisitos

- **REQ-001** — Enviar o lote de correção uma vez e consultar o trabalho persistido enquanto estiver na fila ou processando. A interface informa quantas fotos foram processadas, continua após recarga e permite nova tentativa após falha.
- **REQ-002** — Invalidar lista de submissões e fila de revisão quando o trabalho terminar. Comunicar falha com instrução de retry e não sugerir que a nota foi fechada durante o processamento.
- **REQ-003** — Exibir foto original, número da questão, sugestão, confiança e motivo. A decisão do professor deve ser uma alternativa válida, `Em branco` ou `Anulada`; nenhuma sugestão é selecionada automaticamente como decisão.
- **REQ-004** — Apresentar estado de revisão enquanto houver qualquer questão pendente. Mostrar resultado e nota apenas quando o backend confirmar o fechamento.
- **REQ-005** — Apresentar nota, gabarito, sugestão YOLO, decisão final e motivo de revisão no espelho. Deixar claro quando ainda falta conferência.
- **REQ-006** — Definir estados de carregamento, fila vazia, processamento, sucesso, falha e retry. Usar mensagens acessíveis, teclado, foco visível, áreas de toque adequadas e layout responsivo.
- **REQ-007** — Manter o Vue Query como fonte do estado remoto; cancelar/ignorar consultas obsoletas quando prova ou trabalho selecionado mudar.
- **REQ-008** — Identificar a revisão OCR usada para produzir a sugestão na tela de revisão e no espelho, sem ocultar a revisão manual.

## Critérios de aceitação

- **AC-001** — O usuário vê o trabalho persistido e seu estado até conclusão ou falha.
- **AC-002** — Recarregar durante o processamento não cancela nem duplica o trabalho; o botão de correção permite reassociar-se à tarefa ativa.
- **AC-003** — Cada resposta sugerida exige ação explícita do professor; leitura ausente pode ser marcada em branco ou receber outra decisão após inspeção da foto.
- **AC-004** — A nota não aparece como final enquanto houver questões pendentes.
- **AC-005** — Erros, salvamentos e mudanças de estado são anunciados sem foco perdido ou rolagem horizontal em telas estreitas.
