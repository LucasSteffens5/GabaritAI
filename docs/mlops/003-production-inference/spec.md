# Serviço de inferência produtiva do par YOLO26

- **ID:** MLOPS-003
- **Status:** concluída
- **Última atualização:** 2026-12-08
- **Relacionadas:** [BACKEND-007](../../backend/007-production-yolo-grading/spec.md) · [MLOPS-002](../002-dual-runtime-training/spec.md)

O fallback por imagem quando o detector de alternativas não consegue associar uma marca está especificado em [MLOPS-004](../004-image-answer-fallback/spec.md).

## Objetivo

Servir na rede privada do Compose os dois checkpoints YOLO26 selecionados, com o mesmo contrato de classes e tamanhos de imagem esperado pela aplicação.

## Artefato selecionado

O diretório de origem local contém `stage1/weights/best.pt` (SHA256 `6438a14414f302641aceca397f88bacb575eef62572c1de9d6f5ebebd8bbea94`) e `stage2/weights/best.pt` (SHA256 `ba25d01d6ea80d5219987278e2493b49c6fc673640ff71852bcb4a7bcf370c68`). A etapa 1 usa classe `question`, imgsz 1024. A etapa 2 usa classes `option` e `response`, imgsz 1280. Os artefatos são privados, montados como leitura e ficam fora do Git.

O reconhecimento textual usa `PaddlePaddle/latin_PP-OCRv5_mobile_rec`, revisão Hugging Face `ab2cd5cc5fa6309be2e5acdfe66eca2c2c127d57`, CPU e PaddleOCR 3.8.0/PaddlePaddle 3.2.0. A revisão é baixada durante o build da imagem e carregada localmente. A caixa `response` do YOLO escolhe a alternativa marcada; do recorte da caixa `option`, o OCR recebe apenas a região à esquerda onde fica impressa a letra, sem o texto completo da alternativa. A imagem RGB é convertida para BGR conforme o preprocessamento do modelo. A letra vem do texto reconhecido, não da ordem vertical das caixas. A revisão OCR é registrada por resposta.

## Requisitos

- **REQ-001** — Carregar ambos checkpoints no início do processo e não aceitar classes fora do contrato. A prontidão deve falhar se os arquivos não existirem ou não puderem ser carregados.
- **REQ-002** — Expor somente endpoint privado de saúde e leitura. Receber foto e metadados de questão sem qualquer chave de resposta ou dado de aluno.
- **REQ-003** — Normalizar a orientação EXIF e passar a página ao detector de questões. Recortar as regiões e passar cada uma ao detector de alternativas e marcas.
- **REQ-004** — Relacionar questão/alternativa por ordenação vertical somente quando contagem, posição e separação forem coerentes. Emitir incerteza para marca ausente, múltipla ou não associável.
- **REQ-005** — Retornar uma hipótese por questão, confiança quando houver, estado de revisão e a versão SHA256 do par.
- **REQ-006** — Usar GPU se disponível e solicitada; manter execução CPU utilizável sem uma GPU específica. Serializar inferência dentro do processo e limitar entradas ao contrato de upload.
- **REQ-007** — Manter pesos, cache e saídas fora do Git; não alterar dados, pesos nem diretórios de Drive durante a execução da aplicação.
- **REQ-008** — Carregar o modelo OCR pela revisão fixa, forçar execução em CPU e ler o recorte da região da letra no início da alternativa identificada pela marca YOLO. Aceitar apenas uma letra A-Z válida para a questão e confiança OCR de pelo menos `0.85`; manter leituras inválidas, múltiplas ou de baixa confiança em revisão manual.
- **REQ-009** — Retornar e persistir separadamente os identificadores de versão do par YOLO e do OCR. Preservar registros históricos com versão OCR nula e expor a versão nas telas de revisão e no espelho.

## Critérios de aceitação

- **AC-001** — Os hashes calculados no container correspondem aos dois artefatos selecionados.
- **AC-002** — Modelos com mapa de classes incompatível ou arquivo ausente impedem a prontidão.
- **AC-003** — As verificações sintéticas cobrem sugestão, marca ausente, múltiplas marcas, questão ausente e classes incorretas.
- **AC-004** — Uma inferência CPU real carrega o par e responde com a versão do modelo.
- **AC-005** — Serviço e arquivos permanecem restritos à rede interna e montagem somente leitura.
- **AC-006** — Com os pesos YOLO selecionados e OCR real, uma marca detectada direciona somente a região impressa da letra no começo da alternativa ao PaddleOCR executado em CPU. A letra sugerida vem do texto reconhecido mesmo quando não corresponde ao índice vertical; OCR ausente, inválido, ambíguo ou abaixo de `0.85` deixa a resposta sem sugestão.
- **AC-007** — O readiness falha se OCR ou pesos não carregarem. Cada leitura registra a revisão OCR e a versão do par YOLO, sem recalcular respostas históricas após a migração.
