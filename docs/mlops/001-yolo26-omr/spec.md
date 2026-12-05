# MLOPS-001 — Notebook autossuficiente YOLO26m

- **Status:** implementação; execução e avaliação reais no Colab pendentes.
- **Runtime:** Google Colab, sem checkout do repositório nem módulos locais.
- **Entrada canônica:** [`mlops/notebooks/yolo26m_omr_pipeline.ipynb`](../../../mlops/notebooks/yolo26m_omr_pipeline.ipynb).
- **Modelo:** somente pesos pré-treinados `yolo26m.pt` com Ultralytics `8.4.215`.

## Objetivo e dados

Treinar e avaliar detecção para correção de provas de múltipla escolha usando um ZIP enviado manualmente ao Colab. O arquivo contém `dataset_v0` com imagens e rótulos YOLO em `train`, `valid` e `test`, além de `data.yaml`. As cinco classes são `option`, `question`, `question_identifier`, `question_options` e `response`, com IDs de 0 a 4. Os splits são preservados e o conjunto de teste fica reservado para a avaliação final.

## Fluxos

- O fluxo de cinco classes valida o dataset, busca até dez configurações por até 50 épocas e treina a configuração escolhida por até 150 épocas. A seleção usa métricas de validação.
- O fluxo de dois estágios detecta `question` na página e depois `option`/`response` nos recortes. O estágio 1 usa resolução 1024 e até 150 épocas. O estágio 2 oferece uma receita curta de 50 épocas em 640 ou uma receita otimizada de até 200 épocas em 1280.
- As saídas ficam em `/content/`. Checkpoints, dados e resultados devem ser baixados ou copiados antes de encerrar a sessão e permanecem fora do Git.

## Limites e aceite

O notebook demonstra detecções e métricas do detector. Ele não calcula nota oficial, não associa respostas às questões, não executa OCR e não integra com o backend. Qualidade no dataset real depende da avaliação final. Recortes nas bordas e seleção de checkpoints precisam ser conferidos antes de interpretar as demonstrações.

O notebook deve abrir como JSON válido e suas células Python devem passar pela checagem de sintaxe do CI. A validação de uma sessão limpa no Colab, treino curto, avaliação e inferência CPU ainda precisa ser registrada em `tasks.md`.
