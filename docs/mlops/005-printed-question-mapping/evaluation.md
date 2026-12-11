# Avaliação da leitura de alternativas

## Execução

- Data: 2026-12-11.
- Runtime: container Compose, CPU, pesos YOLO stage 1 e stage 2 reais e PaddleOCR v5 CPU.
- Split: `stage2/test`, separado por origem. Foram carregadas 113 questões anotadas e 113 foram avaliadas; 99 continham uma marca legível e 14 não tinham uma resposta marcada.
- A rotina foi congelada antes da execução válida. Uma tentativa anterior usou imagem Docker desatualizada e foi descartada; a imagem foi reconstruída e verificada antes desta medição.

## Resultado

| Métrica | Resultado | Limite |
| --- | ---: | ---: |
| Marcações legíveis cobertas | 13/99 (**13,13%**) | ≥ 85% |
| Sugestões corretas | 13 | — |
| Sugestões erradas | 0 | — |
| Falsas sugestões em questões sem marca | 0 | 0 |
| Precisão entre sugestões emitidas | 13/13 (**100%**) | ≥ 98% |
| Questões encaminhadas para revisão | 100/113 (**88,50%**) | — |
| Latência média por recorte | **1,770 s** | informativa |
| Latência p95 por recorte | **4,992 s** | informativa |

Motivos de revisão observados: 50 recortes com muitas linhas candidatas, 26 sequências de rótulos não legíveis, 16 conjuntos de alternativas incompletos, 7 sem marca única e 1 com marca múltipla.

## Decisão de liberação

A precisão passou, mas a cobertura não. `AUTO_ANSWER_SUGGESTIONS_ENABLED` usa `false` por padrão e o serviço remove qualquer letra sugerida antes de responder à aplicação. A localização de questões, as regiões e o estado do OCR continuam disponíveis para a revisão manual. Uma sugestão nova só pode ser habilitada após uma avaliação independente atingir simultaneamente 85% de cobertura e 98% de precisão.

## Limitações

- `valid-ia` contém 34 fotos completas sem anotações independentes. As imagens foram inspecionadas qualitativamente e incluem páginas de uma e duas colunas, sombras, inclinação, marcas manuscritas, tabelas, mapas e gráficos. Não foram calculadas métricas de acerto nesse diretório.
- O holdout rotulado disponível contém recortes de questões. Ele mede leitura de alternativas e não valida localização e vínculo de números em páginas completas.
- Smoke test em uma página real de duas colunas com questões 36–41: o YOLO encontrou seis caixas de questão, mas o recorte OCR configurado não leu nenhum número com confiança suficiente; portanto, nenhuma caixa foi associada automaticamente e nenhuma resposta foi produzida. As caixas continuaram disponíveis para vínculo manual na revisão. A varredura dos 34 arquivos de `valid-ia` usando 27–30 como números esperados também não produziu associações. Como esses arquivos não têm rótulos independentes de regiões/números, isso registra uma falha de cobertura observada, não uma métrica de precisão nem a ausência dos números nas fotos.
- O fluxo E2E real no Compose passou com a foto de regressão de duas questões (34 e 35), cobrindo upload, Quality Gate, processamento CPU, revisão humana e publicação da nota. Esse resultado valida o fluxo operacional e o caminho de falha segura; não demonstra que o OCR de números funcione em todas as folhas com duas colunas.
- Os pesos YOLO não foram alterados. As fotos e anotações de avaliação permanecem fora do Git.
