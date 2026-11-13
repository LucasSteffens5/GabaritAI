# Quality gate real no upload de fotos

- **ID** BACKEND-006
- **Status** em revisão de aceitação; AC-002 pendente
- **Responsável** Backend
- **Última atualização** 2026-11-12
- **Contratos de origem** [BACKEND-003](../003-batch-upload-quality-gate/spec.md) · [FRONT-003](../../front/003-batch-upload-quality-gate/spec.md)

## Objetivo

Avaliar os pixels de cada foto no upload e orientar o professor a refazer capturas que comprometam a leitura de enunciados, alternativas ou marcações. Antes desta spec, o lote e a substituição simulavam reprovações por marcadores no nome do arquivo, e o upload unitário criava submissões pendentes; esta implementação substitui esses comportamentos para novos envios.

## Requisitos

- **REQ-001 — Integridade da área impressa.** Combinar evidência do contorno da folha, perspectiva e distância do conteúdo às bordas da foto. Aceitar margem estreita e borda inferior parcialmente fora do quadro quando a parte afetada puder ser identificada com evidência suficiente como margem em branco. Reprovar quando houver corte ou oclusão relevante de enunciados, alternativas ou marcações, ou quando a integridade da área impressa não puder ser confirmada. Detectar conteúdo ausente na folha original exigiria uma referência da prova e fica fora do escopo.
- **REQ-002 — Ângulo.** Medir separadamente rotação no plano e distorção de perspectiva antes de retificar a imagem. Usar inclinação das bordas, ângulos internos e relação entre comprimentos de lados opostos. Aceitar inclinações leves dentro dos limites calibrados.
- **REQ-003 — Iluminação e nitidez.** Medir exposição, contraste local e nitidez nos enunciados, alternativas e marcações. Sombras difusas, vincos, fundo texturizado e mão sobre o papel são sinais contextuais. Avaliar se comprometem a leitura, ocultam conteúdo ou impedem confirmar seu enquadramento. Sombras restritas à margem em branco podem ser aceitas.
- **REQ-004 — Orientação.** Usar a triagem existente para apresentar os motivos e permitir a substituição. Para enquadramento, orientar a incluir os quatro cantos e usar fundo contrastante. Para ângulo, orientar a fotografar de cima com o celular paralelo à folha. Para escuridão, orientar a iluminar a folha toda e evitar sombras. Para perda de nitidez, orientar a estabilizar o celular e focar na folha.

## Solução técnica e pesquisa

- **Solução escolhida — OpenCV com Pillow, em CPU.** Reutilizar a validação técnica de JPEG e PNG, normalizar a orientação EXIF e reduzir uma cópia para localizar contornos. Aproximar os contornos por quadriláteros convexos e medir suporte visual das bordas, ocupação do quadro e distância da área impressa ao quadro. Medir a geometria na imagem orientada. Para iluminação e nitidez, projetar temporariamente a folha em um plano retangular e medir percentis de luminância, contraste e nitidez na área impressa. Preservar os bytes originais no armazenamento. O processamento é local, sem pesos ou chamadas externas. OpenCV 4.5 ou superior usa Apache-2.0. Na implementação, fixar `opencv-python-headless` no lockfile e registrar as licenças e avisos do pacote e dos componentes do wheel escolhido. [Licença do OpenCV](https://opencv.org/license/) · [Funções de contorno](https://docs.opencv.org/4.x/dd/d49/tutorial_py_contour_features.html) · [Pacotes Python do OpenCV](https://github.com/opencv/opencv-python)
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
| `TOO_DARK` | Subexposição global ou localizada que compromete a leitura da área impressa. |
| `CROPPED` | Conteúdo impresso cortado ou oculto, ou integridade da área impressa sem evidência suficiente. |
| `DAMAGED_OR_BLURRY` | Perda de nitidez mensurável em regiões impressas. |

Retornar os motivos sustentados pelas medições, sem duplicatas e na ordem da tabela. Avaliar o contorno incerto junto com a perspectiva e a posição da área impressa. Retornar `CROPPED` se essas evidências forem insuficientes para confirmar sua integridade. Reportar outros motivos somente quando houver evidência suficiente para medi-los. Aprovar apenas quando a foto cumprir os critérios aplicáveis, com lista de motivos vazia.

| Operação em `/api/v1` | Comportamento |
| --- | --- |
| `POST /exams/{id}/submissions` | Mantém `201` e passa a devolver `APPROVED` ou `REJECTED` para novos envios tecnicamente válidos. |
| `POST /exams/{id}/submissions/batch` | Mantém o envelope por índice. Fotos tecnicamente válidas, inclusive reprovadas, são persistidas para triagem. Arquivos tecnicamente inválidos aparecem em `errors`. |
| `PATCH /submissions/{id}/replace-image` | Reavalia a nova foto. Se o envio falhar, preserva a foto anterior e seu resultado. |

Manter os formatos de resposta, as enumerações e os limites técnicos vigentes. Falha operacional do gate retorna `503 DEPENDENCY_UNAVAILABLE` com a compensação de arquivos prevista em BACKEND-003. Preservar submissões históricas sem migração ou reavaliação automática, incluindo `PENDING` e aprovações do stub. Uma aprovação histórica pode ter sido produzida pelo stub e, nesse caso, não comprova análise por pixels. A elegibilidade para correção continua restrita a `APPROVED`.

## Critérios de aceite

- **AC-001 — Anexos privados.** Reprovar os quatro exemplos fornecidos com `CROPPED`: História (5), História (1), Inglês (3) e Inglês (10). Acrescentar `BAD_ANGLE` somente quando a geometria permitir medir a distorção. Manter as fotos privadas fora do Git e usar imagens sintéticas equivalentes na suíte versionada.
- **AC-002 — Calibração e avaliação.** Separar os conjuntos rotulados de calibração e aceite por folha e sessão de captura. Versionar a resolução de análise, as métricas e os limites escolhidos antes da avaliação reservada. Exigir no aceite a rejeição dos quatro anexos e de todos os casos rotulados com perda de enunciado ou alternativa. Adotar como meta inicial aceitar pelo menos 95% das fotos válidas do conjunto reservado. Informar denominadores, contagens e erros por motivo. Medir latência p95 e pico de memória em CPU, inclusive em lote de 20 fotos, e registrar as condições da medição.
- **AC-003 — Regras por pixels.** Usar TDD para cobrir foto válida, sombra localizada, fundo escuro com folha iluminada, margem inferior em branco parcialmente cortada, cortes de conteúdo em diferentes bordas, enquadramento ambíguo, rotação, perspectiva, desfoque e orientação EXIF. A mesma imagem com nomes distintos deve produzir a mesma decisão e os mesmos motivos.
- **AC-004 — Fluxos de upload.** Testar os três caminhos, incluindo lote misto, falha operacional, rollback e reenvio. Confirmar que a triagem exibe os motivos e que uma substituição aprovada move o cartão para a seção de fotos prontas. Executar as verificações pertinentes conforme os [comandos Docker Compose do projeto](../../../README.md).

- **AC-005 — Regressão com as fotos rotuladas.** Reproduzir as 17 decisões esperadas da tabela abaixo. Usar as 5 fotos que devem passar e as 12 que devem ser reprovadas para calibração e regressão. Aplicar AC-002 em um conjunto independente.

## Fotos rotuladas para calibração e regressão

As pastas **passa** e **nao passa** definem a decisão esperada. As características são observações visuais. Cada foto pode reunir vários defeitos e o rótulo só indica a decisão final. A amostra não isola escuridão severa nem desfoque severo. A adequação ao YOLO11 será medida quando houver um detector disponível.

| Esperado | Foto | Características a avaliar |
| --- | --- | --- |
| Passa | Gabarito História (2) | Folha quase frontal, margem estreita, sombras difusas mais fortes na área em branco e questões legíveis. |
| Passa | Gabarito História (7) | Bordas laterais distinguíveis, perspectiva leve, ondulações e iluminação suficiente na área impressa. |
| Passa | Gabarito Inglês | Folha quase frontal, leve ondulação, contraste suficiente entre papel e fundo e marcações legíveis. |
| Passa | Gabarito Matemática (6) | Contorno praticamente inteiro, leve perspectiva, margem estreita e vincos sem prejudicar a leitura. |
| Passa | Respostas Inglês (12) | Folha quase frontal, pouco espaço ao redor, sombra suave e última alternativa visível. |
| Não passa | Gabarito História (1) | Folha em diagonal, lados saindo do quadro e perspectiva oblíqua. |
| Não passa | Gabarito História (4) | Mão sobre o papel, folha curvada e borda inferior fora do quadro. |
| Não passa | Gabarito História (6) | Inclinação lateral e contorno incompleto na região inferior. |
| Não passa | Gabarito Matemática (1) | Perspectiva forte, margens laterais cortadas e impressão menor na parte distante da câmera. |
| Não passa | Gabarito Matemática (2) | Folha inclinada, parte da lateral direita fora do quadro e canto inferior esquerdo ausente. |
| Não passa | Gabarito Matemática (3) | Folha inclinada, bordas fora do quadro e sombra na região inferior. |
| Não passa | Respostas Inglês (10) | Inclinação lateral, contorno incompleto e vincos com o texto ainda legível. |
| Não passa | Respostas Inglês (3) | Inclinação lateral, contorno incompleto e alternativas da última questão rente à borda esquerda da foto. |
| Não passa | Respostas Inglês (6) | Inclinação lateral, contorno incompleto e início de linhas da última questão junto à borda esquerda. |
| Não passa | Respostas Inglês (9) | Folha inclinada, bordas superiores e laterais próximas ao quadro ou fora dele. |
| Não passa | Respostas História (1) | Folha em diagonal, contorno incompleto em vários lados e texto legível. |
| Não passa | Respostas História (5) | Folha em diagonal, laterais fora do quadro e sombra na região inferior. |

Calibrar rotação e perspectiva separadamente com os exemplos quase frontais e em diagonal. Manter as fotos e os caminhos locais fora do Git. Registrar a versão do gate, os parâmetros e a decisão de cada foto antes e depois do refinamento.

## Refinamento medido · `opencv-quality-gate-5`

A versão refinada combina a confiança do contorno com a posição da impressão em relação ao quadro. Quando o quadrilátero completo não é confirmado, o fallback procura uma região grande com suporte em pelo menos três bordas visíveis ou contraste textural no anel externo da imagem. O anel contextual evita aprovar uma página sem contorno nem diferença visual em relação ao fundo. Para uma borda inferior que sai do quadro, ainda exige impressão mensurável, ausência de tinta junto ao quadro, faixa inferior suficientemente clara e inclinação dentro dos limites. Cantos extrapolados não entram como evidência.

Antes de aceitar ou reprovar uma página, medir rotação e perspectiva antes da retificação quando há quadrilátero. Sem quadrilátero, usar a orientação e a dispersão angular de linhas impressas longas como evidência parcial; se exceder os limites, retornar `BAD_ANGLE` e também `CROPPED`, pois a integridade não foi confirmada. Iluminação e nitidez são medidas nas regiões associadas à impressão quando há pixels suficientes, inclusive no caminho de contorno incompleto. O gate não usa OCR.

Parâmetros congelados para a próxima avaliação independente:

| Medida | Parâmetro da versão 5 |
| --- | --- |
| Redução de análise | Máximo de 1200 × 1200 pixels; orientação EXIF aplicada apenas à cópia de análise. |
| Contorno completo | Área mínima da página de 15% do quadro; suporte mínimo de 60% por borda em raio de 10 pixels; diferença de luminância de 4 níveis ou mais em pelo menos 25% das amostras próximas e 35% das amostras distantes, avaliadas a 0,8% e 1,6% da menor dimensão. |
| Contorno parcial | Componente de página com ocupação mínima de 15%; pelo menos três bordas com contraste consistente ou pelo menos 10% do anel externo (5% de largura) com desvio local de luminância de 6 ou mais, usando janela 9 × 9. A confirmação parcial também exige uma faixa inferior com luminância mínima de 130 em pelo menos 45% dos pixels. |
| Distância da impressão ao quadro | Faixa de análise de 1,5% da menor dimensão. A reprovação por tinta no quadro exige pelo menos `max(40, 0,45 × largura)` pixels na faixa. A folga da folha não é um veto isolado. |
| Rotação e perspectiva | Com quadrilátero: rotação máxima de 12°, desvio máximo de canto de 18° e razão máxima de 1,35 entre lados opostos. Sem quadrilátero: rotação parcial máxima de 4° e dispersão angular p90–p10 máxima de 10°. |
| Máscara de impressão | Diferença local de pelo menos 45 níveis contra fundo Gaussiano de sigma 12, fundo local de luminância mínima 160 e pixel medido abaixo de 150. |
| Iluminação | Percentil 70 da área impressa abaixo de 115 reprova. Também reprova com pelo menos duas regiões da grade 4 × 4 abaixo de 125, ou com uma região da grade 8 × 8 abaixo de 125 e pelo menos 45 níveis abaixo da referência iluminada. |
| Nitidez | Medida pela variância do Laplaciano em pixels associados à impressão; proporção mínima mensurável de 0,1%; valor abaixo de 24 reprova. |

Os limites acima são uma calibração de regressão sobre as 17 imagens rotuladas e casos sintéticos. Permanecem congelados para AC-002; qualquer ajuste após consultar o conjunto independente exige reservar outro conjunto de aceite.

### Resultados B06-03 e regressão refinada

A medição da versão entregue `opencv-quality-gate-4` nas 17 imagens rejeitou todas com `CROPPED`: houve **5 falsas rejeições em 5 fotos válidas** e **0 falsos aceites em 12 fotos inválidas**. A tabela compara as saídas registradas daquela versão com a versão 5 refinada:

| Esperado | Foto | Versão 4 | Versão 5 |
| --- | --- | --- | --- |
| Aprovar | Gabarito História (2) | Rejeitar · `CROPPED` | Aprovar |
| Aprovar | Gabarito História (7) | Rejeitar · `CROPPED` | Aprovar |
| Aprovar | Gabarito Inglês | Rejeitar · `CROPPED` | Aprovar |
| Aprovar | Gabarito Matemática (6) | Rejeitar · `CROPPED` | Aprovar |
| Aprovar | Respostas Inglês (12) | Rejeitar · `CROPPED` | Aprovar |
| Reprovar | Gabarito História (1) | Rejeitar · `CROPPED` | Rejeitar · `BAD_ANGLE`, `CROPPED` |
| Reprovar | Gabarito História (4) | Rejeitar · `CROPPED` | Rejeitar · `CROPPED` |
| Reprovar | Gabarito História (6) | Rejeitar · `CROPPED` | Rejeitar · `BAD_ANGLE`, `TOO_DARK`, `CROPPED` |
| Reprovar | Gabarito Matemática (1) | Rejeitar · `CROPPED` | Rejeitar · `BAD_ANGLE`, `TOO_DARK`, `CROPPED` |
| Reprovar | Gabarito Matemática (2) | Rejeitar · `CROPPED` | Rejeitar · `BAD_ANGLE`, `CROPPED` |
| Reprovar | Gabarito Matemática (3) | Rejeitar · `CROPPED` | Rejeitar · `BAD_ANGLE`, `CROPPED` |
| Reprovar | Respostas Inglês (10) | Rejeitar · `CROPPED` | Rejeitar · `BAD_ANGLE`, `CROPPED` |
| Reprovar | Respostas Inglês (3) | Rejeitar · `CROPPED` | Rejeitar · `BAD_ANGLE`, `TOO_DARK`, `CROPPED` |
| Reprovar | Respostas Inglês (6) | Rejeitar · `CROPPED` | Rejeitar · `BAD_ANGLE`, `TOO_DARK`, `CROPPED` |
| Reprovar | Respostas Inglês (9) | Rejeitar · `CROPPED` | Rejeitar · `BAD_ANGLE`, `CROPPED` |
| Reprovar | Respostas História (1) | Rejeitar · `CROPPED` | Rejeitar · `BAD_ANGLE`, `CROPPED` |
| Reprovar | Respostas História (5) | Rejeitar · `CROPPED` | Rejeitar · `BAD_ANGLE`, `CROPPED` |

Na versão 5: **5/5 válidas aprovadas**, **12/12 inválidas rejeitadas**, **0 falsas rejeições** e **0 falsos aceites** no conjunto de regressão. Os quatro anexos originais foram rejeitados com `CROPPED`; História (5), História (1) e Inglês (10) também retornaram `BAD_ANGLE`, e Inglês (3) retornou `BAD_ANGLE` e `TOO_DARK` além de `CROPPED`. Imagens, caminhos locais e dados de pessoas permanecem fora do Git.

### Casos sintéticos e desempenho da versão 5

Os testes versionados cobrem pares controlados em que muda um fator por vez: margem inferior em branco versus alternativa cortada, perspectiva leve versus forte, sombra na margem versus sombra sobre texto, texto nítido versus desfocado e mão na margem versus mão sobre impressão. Também cobrem cortes em cada borda, textura de fundo, contorno sem contraste, orientação EXIF, iluminação global e combinações de motivos.

**Desempenho em CPU no Docker Compose:** análise limitada a 1200 × 1200; 40 avaliações individuais com p95 de **550,1 ms**; 20 lotes de 20 avaliações sequenciais com p95 total de **8,84 s**; pico de RSS de **172,7 MiB** no mesmo processo. As medições reciclaram as 17 imagens privadas rotuladas e não representam uma garantia de produção.

O conjunto independente por folha e sessão não foi fornecido. Portanto, a meta de aceitar pelo menos 95% das fotos válidas e rejeitar todos os cortes de conteúdo independentes permanece **pendente**; manter o PR em rascunho até concluir AC-002.

## Histórico da versão entregue

O adaptador em `IImageQualityGate` está implementado como `opencv-quality-gate-4`. Ele normaliza EXIF para análise, reduz uma cópia a no máximo 1200 × 1200 pixels e preserva os bytes originais. Os valores abaixo são a configuração inicial validada com imagens sintéticas; **não são limites calibrados nem congelados para o aceite reservado**:

| Medida | Configuração inicial no código |
| --- | --- |
| Folha | ocupação mínima de 15% do quadro e margem mínima de 1%; suporte de borda de 60% a até 10 pixels. |
| Confirmação do contorno | contraste mínimo de 4 níveis de cinza, comparado a 0,8% e 1,6% da menor dimensão; suporte em pelo menos 25% das amostras próximas e 35% das distantes; diferença de polaridade é rejeitada quando ambas têm suporte em 50% ou mais. |
| Rotação e perspectiva | rotação máxima de 12°, desvio máximo de canto de 18° e razão máxima de 1,35 entre lados opostos. |
| Iluminação | percentil 70 da folha abaixo de 115 reprova; em grade 4 × 4, pelo menos duas regiões com percentil 70 abaixo de 125 também reprovam. Uma grade fina 8 × 8 detecta sombra localizada quando uma região fica abaixo de 125 e pelo menos 45 níveis abaixo da referência iluminada (percentil 75 das regiões finas). |
| Nitidez impressa | máscara de impressão baseada em contraste local de pelo menos 12 níveis, fundo local Gaussiano 31 × 31 e proporção mínima de pixels impressos de 0,1%; a variância do Laplaciano abaixo de 24 reprova. Sem impressão suficiente para medir, não se infere desfoque. |

### Evidência da versão entregue

- Os quatro anexos privados foram avaliados e cada um retornou `REJECTED` com `CROPPED`. Nenhum recebeu `BAD_ANGLE`, pois a geometria completa não pôde ser confirmada.
- A pasta privada `BaseProvas` continha 39 imagens no ensaio local com a versão `opencv-quality-gate-4`: 1 foi aprovada e 38 retornaram `CROPPED`. A pasta não tinha rótulos de qualidade nem separação documentada por folha e sessão; essa distribuição **não estima** a taxa de aceitação de fotos válidas.
- Os casos sintéticos cobrem folha completa, cortes nas quatro bordas, enquadramento incerto, fundo texturizado de baixo contraste, fundo escuro com folha iluminada, sombra ampla e pequena sobre texto, rotação, perspectiva, EXIF, desfoque, página sem impressão mensurável e combinações de motivos.
- A meta de aceitação de pelo menos 95% de fotos válidas, a rejeição de todos os cortes de conteúdo do conjunto reservado e a nova medição de desempenho após o refinamento permanecem **pendentes**. É necessário fornecer ou rotular um conjunto independente por folha e sessão; não usar as 39 imagens sem rótulos como conjunto de aceite.
- **Desempenho observado em CPU:** no container backend do Compose, com cópia de análise limitada a 1200 × 1200, 40 avaliações individuais tiveram p95 de **291,8 ms**; 20 lotes sequenciais de 20 imagens tiveram p95 total de **8,02 s**; o pico de RSS do processo foi **150,4 MiB**. O benchmark usou os arquivos locais privados; não representa uma comparação entre ambientes ou o desempenho de produção.

A implementação permanece em revisão até calibrar os limites em um conjunto separado e executar novamente o aceite reservado. Se a taxa de falsos cortes das fotos válidas ficar acima da meta, ajustar no conjunto de calibração e reservar um novo conjunto de aceite antes de voltar a avaliar.
