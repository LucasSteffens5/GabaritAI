# Fallback de leitura de alternativas pela imagem

- **ID:** MLOPS-004
- **Status:** concluída
- **Relacionadas:** [BACKEND-008](../../backend/008-image-reading-provenance/spec.md) · [FRONT-007](../../front/007-reading-feedback/spec.md) · [MLOPS-003](../003-production-inference/spec.md)

## Objetivo

Recuperar sugestões de resposta quando o segundo YOLO não localizar alternativas ou não permitir uma associação segura, mantendo os dois checkpoints atuais e a execução OCR em CPU.

## Regras de leitura

- A etapa 1 continua localizando e ordenando as questões. A etapa 2 continua sendo a primeira opção para alternativas e marcas.
- No fallback, a imagem da questão é analisada na margem esquerda. Linhas candidatas precisam formar uma sequência vertical regular e única. Quando existirem caixas de alternativa YOLO separadas, seus centros verticais ancoram o alinhamento e impedem que linhas do enunciado virem alternativas.
- O OCR reconhece os rótulos em CPU. A sequência deve corresponder a todas as alternativas cadastradas, com confiança mínima de `0.55`. Uma única letra ilegível pode ser recuperada pela posição somente quando todas as demais letras estiverem legíveis e coerentes e a marca corresponder exatamente à lacuna.
- A tinta de cada linha é comparada com as outras linhas da mesma questão por contraste local e componentes conectados. Somente uma linha com evidência de marca acima das demais pode gerar sugestão.
- Marca ausente, marca múltipla, sequência incompleta, rótulo divergente ou associação ambígua não geram alternativa. O resultado permanece na fila de revisão.
- A leitura nunca recebe o gabarito. Toda sugestão requer confirmação humana antes da nota oficial.
- Erros e motivos enviados à aplicação devem ser específicos, amigáveis e em português.

## Critérios de aceitação

- **AC-001** — Os dois hashes YOLO permanecem os já aprovados e o fallback executa em CPU.
- **AC-002** — A foto local de regressão, com os pesos reais, produz B e E na ordem da folha; OCR é executado nas duas questões.
- **AC-003** — Folha sem marca, com duas marcas, com rótulo rasurado e com alternativas cortadas não produz resposta quando não houver evidência suficiente.
- **AC-004** — A origem da leitura e a execução do OCR acompanham cada resultado; o gabarito não é passado ao serviço de inferência.
- **AC-005** — O fluxo completo registra a sugestão na revisão e só publica a nota depois das decisões humanas.
- **AC-006** — Métricas de acerto, erro, revisão e latência usam imagens rotuladas independentes da foto de regressão.

## Avaliação realizada

O detector e o fallback foram executados com os pesos YOLO reais e OCR em CPU. A foto de regressão deste relato produziu, na ordem da folha, B e E; ambas as leituras vieram de `image_analysis`, executaram OCR e passaram pelo fluxo real de upload, correção persistida, revisão e nota. A nota `10,0` só foi publicada depois da confirmação humana das duas respostas.

O limite OCR do fallback foi ajustado usando somente `valid`. O split `test`, separado por origem da prova e não usado no ajuste, foi avaliado uma vez após congelar a rotina:

| Split | Questões rotuladas | Avaliadas | Respondíveis | Sugestões | Certas | Erradas | Revisão manual | Latência média | p95 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `valid` (calibração) | 112 | 107 | 89 | 9 | 9 | 0 | 91,59% | 1,963 s | 5,703 s |
| `test` (avaliação final) | 113 | 113 | 99 | 10 | 10 | 0 | 91,15% | 2,037 s | 5,734 s |

As latências são por questão em CPU no Compose. O resultado atende ao critério conservador de zero sugestão errada observada, mas a cobertura automática é baixa: cerca de 10% das questões respondíveis receberam sugestão em `test`. Portanto, a liberação é para correção assistida, com toda resposta confirmada por um professor; a aplicação não fecha nota apenas com uma hipótese automática.
