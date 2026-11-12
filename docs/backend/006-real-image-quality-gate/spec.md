# Quality gate real no upload de fotos

- **ID** BACKEND-006
- **Status** em revisão de aceitação; AC-002 pendente
- **Responsável** Backend
- **Última atualização** 2026-11-12
- **Contratos de origem** [BACKEND-003](../003-batch-upload-quality-gate/spec.md) · [FRONT-003](../../front/003-batch-upload-quality-gate/spec.md)

## Objetivo

Avaliar os pixels de cada foto no upload e orientar o professor a refazer capturas que comprometam a leitura de enunciados, alternativas ou marcações. Antes desta spec, o lote e a substituição simulavam reprovações por marcadores no nome do arquivo, e o upload unitário criava submissões pendentes; esta implementação substitui esses comportamentos para novos envios.

## Requisitos

- **REQ-001 — Folha inteira.** Exigir uma única folha com os quatro cantos e as quatro bordas confirmáveis, folga visível em relação ao quadro e ocupação suficiente da imagem. Reprovar cortes mesmo quando atingirem apenas a margem. A regra cobre enunciados e alternativas cortados pelo enquadramento. Conferir conteúdo encoberto ou já ausente na folha impressa exigiria uma referência da prova e fica fora do escopo.
- **REQ-002 — Ângulo.** Medir separadamente rotação no plano e distorção de perspectiva antes de retificar a imagem. Usar inclinação das bordas, ângulos internos e relação entre comprimentos de lados opostos. Aceitar inclinações leves dentro dos limites calibrados.
- **REQ-003 — Iluminação e nitidez.** Avaliar subexposição global e sombras localizadas na folha, com atenção às regiões impressas. Medir perda de nitidez nas áreas com impressão. O fundo da foto fica fora dessas medições.
- **REQ-004 — Orientação.** Usar a triagem existente para apresentar os motivos e permitir a substituição. Para enquadramento, orientar a incluir os quatro cantos e usar fundo contrastante. Para ângulo, orientar a fotografar de cima com o celular paralelo à folha. Para escuridão, orientar a iluminar a folha toda e evitar sombras. Para perda de nitidez, orientar a estabilizar o celular e focar na folha.

## Solução técnica e pesquisa

- **Solução escolhida — OpenCV com Pillow, em CPU.** Reutilizar a validação técnica de JPEG e PNG, normalizar a orientação EXIF e reduzir uma cópia para localizar contornos. Aproximar os contornos por quadriláteros convexos e confirmar suporte visual ao longo de cada borda, margem mínima e ocupação do quadro. Medir a geometria na imagem orientada. Para iluminação e nitidez, projetar temporariamente a folha em um plano retangular e medir percentis de luminância global e por região e nitidez nas regiões impressas. Preservar os bytes originais no armazenamento. O processamento é local, sem pesos ou chamadas externas. OpenCV 4.5 ou superior usa Apache-2.0. Na implementação, fixar `opencv-python-headless` no lockfile e registrar as licenças e avisos do pacote e dos componentes do wheel escolhido. [Licença do OpenCV](https://opencv.org/license/) · [Funções de contorno](https://docs.opencv.org/4.x/dd/d49/tutorial_py_contour_features.html) · [Pacotes Python do OpenCV](https://github.com/opencv/opencv-python)
- **DocAligner — Detecção pronta de cantos.** O código e o artefato publicado consultado declaram Apache-2.0. O modelo pode extrapolar cantos fora da imagem, então a integridade da captura ainda exige evidência visual das bordas. Considerar esse candidato se a avaliação identificar rejeições excessivas de folhas completas com contornos difíceis. [Código](https://github.com/DocsaidLab/DocAligner) · [Artefato publicado](https://docsaid.org/fr/models/docaligner) · [Limitações](https://docsaid.org/en/playground/docaligner)
- **PaddleOCR — Pré-processamento pronto.** O projeto Apache-2.0 oferece orientação e retificação. Essas operações podem preparar a imagem para leitura. Os critérios de aceitação da captura continuariam sendo definidos pelo projeto. [Código e licença do PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR) · [Pré-processamento de documentos](https://www.paddleocr.ai/latest/en/version3.x/pipeline_usage/doc_preprocessor.html)
- **Google Document AI — Avaliação pronta em serviço gerenciado.** O Enterprise Document OCR oferece pontuação de qualidade e sinaliza defeitos como escuridão e corte. A adoção envolveria enviar as fotos a um serviço externo. [Análise de qualidade do Document AI](https://docs.cloud.google.com/document-ai/docs/enterprise-document-ocr#image-quality-analysis)
- **YOLO11 — Correção futura.** Quando houver um detector treinado, reavaliar os limites de captura com métricas de detecção de questões e alternativas. A Ultralytics oferece YOLO11 sob AGPL-3.0 e licença Enterprise. [Documentação do YOLO11](https://docs.ultralytics.com/models/yolo11/)

## Contratos e integração

Substituir o adaptador que usa marcadores de nome por uma implementação de `IImageQualityGate` que avalia pixels. Compartilhar a avaliação entre o POST unitário, o POST em lote e o PATCH de substituição. Executar o processamento de CPU fora do loop assíncrono, com concorrência limitada e processamento sequencial dentro de cada lote.

`QUALITY_GATE_MAX_CONCURRENCY` configura o máximo de avaliações simultâneas por processo e começa em `1`. A trava é compartilhada entre os três caminhos de upload. Cada lote mantém avaliação sequencial e abre a transação de escrita depois de terminar todas as avaliações.

| Código existente | Condição de reprovação |
| --- | --- |
| `BAD_ANGLE` | Rotação ou perspectiva excessiva com geometria mensurável. |
| `TOO_DARK` | Subexposição global ou localizada na folha. |
| `CROPPED` | Folha parcial, encostada no quadro, com ocupação insuficiente ou cujo contorno completo não pôde ser confirmado. |
| `DAMAGED_OR_BLURRY` | Perda de nitidez mensurável em regiões impressas. |

Retornar os motivos sustentados pelas medições, sem duplicatas e na ordem da tabela. Um contorno incerto gera `CROPPED` e orientação para refazer o enquadramento. Reportar outros motivos somente quando houver evidência suficiente para medi-los. Aprovar apenas quando a foto cumprir os critérios aplicáveis, com lista de motivos vazia.

| Operação em `/api/v1` | Comportamento |
| --- | --- |
| `POST /exams/{id}/submissions` | Mantém `201` e passa a devolver `APPROVED` ou `REJECTED` para novos envios tecnicamente válidos. |
| `POST /exams/{id}/submissions/batch` | Mantém o envelope por índice. Fotos tecnicamente válidas, inclusive reprovadas, são persistidas para triagem. Arquivos tecnicamente inválidos aparecem em `errors`. |
| `PATCH /submissions/{id}/replace-image` | Reavalia a nova foto. Se o envio falhar, preserva a foto anterior e seu resultado. |

Manter os formatos de resposta, as enumerações e os limites técnicos vigentes. Falha operacional do gate retorna `503 DEPENDENCY_UNAVAILABLE` com a compensação de arquivos prevista em BACKEND-003. Preservar submissões históricas sem migração ou reavaliação automática, incluindo `PENDING` e aprovações do stub. Uma aprovação histórica pode ter sido produzida pelo stub e, nesse caso, não comprova análise por pixels. A elegibilidade para correção continua restrita a `APPROVED`.

## Critérios de aceite

- **AC-001 — Anexos privados.** Reprovar os quatro exemplos fornecidos com `CROPPED`: História (5), História (1), Inglês (3) e Inglês (10). Acrescentar `BAD_ANGLE` somente quando a geometria permitir medir a distorção. Manter as fotos privadas fora do Git e usar imagens sintéticas equivalentes na suíte versionada.
- **AC-002 — Calibração e avaliação.** Separar os conjuntos rotulados de calibração e aceite por folha e sessão de captura. Versionar a resolução de análise, as métricas e os limites escolhidos antes da avaliação reservada. Exigir no aceite a rejeição dos quatro anexos e de todos os casos rotulados com perda de enunciado ou alternativa. Adotar como meta inicial aceitar pelo menos 95% das fotos válidas do conjunto reservado. Informar denominadores, contagens e erros por motivo. Medir latência p95 e pico de memória em CPU, inclusive em lote de 20 fotos, e registrar as condições da medição.
- **AC-003 — Regras por pixels.** Usar TDD para cobrir foto válida, sombra localizada, fundo escuro com folha iluminada, cortes de margem e de conteúdo em diferentes bordas, enquadramento ambíguo, rotação, perspectiva, desfoque e orientação EXIF. A mesma imagem com nomes distintos deve produzir a mesma decisão e os mesmos motivos.
- **AC-004 — Fluxos de upload.** Testar os três caminhos, incluindo lote misto, falha operacional, rollback e reenvio. Confirmar que a triagem exibe os motivos e que uma substituição aprovada move o cartão para a seção de fotos prontas. Executar as verificações pertinentes conforme os [comandos Docker Compose do projeto](../../../README.md).

## Decisões a validar na implementação

Os limites de resolução, margem, ocupação, luminância, nitidez e ângulo serão definidos pela calibração. Os quatro anexos são referências de enquadramento. A avaliação de escuridão, nitidez e ângulo isolados exige casos próprios. A adequação ao YOLO11 será medida quando houver um detector disponível.

## Registro da implementação e calibração pendente

O adaptador em `IImageQualityGate` está implementado como `opencv-quality-gate-4`. Ele normaliza EXIF para análise, reduz uma cópia a no máximo 1200 × 1200 pixels e preserva os bytes originais. Os valores abaixo são a configuração inicial validada com imagens sintéticas; **não são limites calibrados nem congelados para o aceite reservado**:

| Medida | Configuração inicial no código |
| --- | --- |
| Folha | ocupação mínima de 15% do quadro e margem mínima de 1%; suporte de borda de 60% a até 10 pixels. |
| Confirmação do contorno | contraste mínimo de 4 níveis de cinza, comparado a 0,8% e 1,6% da menor dimensão; suporte em pelo menos 25% das amostras próximas e 35% das distantes; diferença de polaridade é rejeitada quando ambas têm suporte em 50% ou mais. |
| Rotação e perspectiva | rotação máxima de 12°, desvio máximo de canto de 18° e razão máxima de 1,35 entre lados opostos. |
| Iluminação | percentil 70 da folha abaixo de 115 reprova; em grade 4 × 4, pelo menos duas regiões com percentil 70 abaixo de 125 também reprovam. Uma grade fina 8 × 8 detecta sombra localizada quando uma região fica abaixo de 125 e pelo menos 45 níveis abaixo da referência iluminada (percentil 75 das regiões finas). |
| Nitidez impressa | máscara de impressão baseada em contraste local de pelo menos 12 níveis, fundo local Gaussiano 31 × 31 e proporção mínima de pixels impressos de 0,1%; a variância do Laplaciano abaixo de 24 reprova. Sem impressão suficiente para medir, não se infere desfoque. |

### Evidência disponível

- Os quatro anexos privados foram avaliados e cada um retornou `REJECTED` com `CROPPED`. Nenhum recebeu `BAD_ANGLE`, pois a geometria completa não pôde ser confirmada.
- A pasta privada `BaseProvas` continha 39 imagens no ensaio local com a versão `opencv-quality-gate-4`: 1 foi aprovada e 38 retornaram `CROPPED`. A pasta não tinha rótulos de qualidade nem separação documentada por folha e sessão; essa distribuição **não estima** a taxa de aceitação de fotos válidas.
- Os casos sintéticos cobrem folha completa, cortes nas quatro bordas, enquadramento incerto, fundo texturizado de baixo contraste, fundo escuro com folha iluminada, sombra ampla e pequena sobre texto, rotação, perspectiva, EXIF, desfoque, página sem impressão mensurável e combinações de motivos.
- A meta de aceitação de pelo menos 95% de fotos válidas, a rejeição de todos os cortes de conteúdo do conjunto reservado e o desempenho no lote de 20 permanecem **pendentes**. É necessário fornecer ou rotular um conjunto independente por folha e sessão; não usar as 39 imagens sem rótulos como conjunto de aceite.
- **Desempenho observado em CPU:** no container backend do Compose, com cópia de análise limitada a 1200 × 1200, 40 avaliações individuais tiveram p95 de **291,8 ms**; 20 lotes sequenciais de 20 imagens tiveram p95 total de **8,02 s**; o pico de RSS do processo foi **150,4 MiB**. O benchmark usou os arquivos locais privados; não representa uma comparação entre ambientes ou o desempenho de produção.

A implementação permanece em revisão até calibrar os limites em um conjunto separado e executar novamente o aceite reservado. Se a taxa de falsos cortes das fotos válidas ficar acima da meta, ajustar no conjunto de calibração e reservar um novo conjunto de aceite antes de voltar a avaliar.
