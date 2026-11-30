# MLOps — YOLO11m no Colab

## Variante YOLO26m

[`notebooks/yolo26m_omr_pipeline.ipynb`](notebooks/yolo26m_omr_pipeline.ipynb) é a variante separada solicitada, derivada do notebook atual. Usa `yolo26m.pt` em todos os treinos e `ultralytics==8.4.215`, versão estável mais recente consultada no [PyPI](https://pypi.org/project/ultralytics/) em 2026-11-19. YOLO26 é a família lançada atual; a [documentação oficial](https://docs.ultralytics.com/models/yolo26/) ainda apresenta YOLO27 como não lançado.

Preserva os fluxos original e de dois estágios, classes e receitas; remove as saídas antigas. Os datasets derivados e resultados dos estágios recebem caminhos exclusivos `dataset_yolo26m_stage1/2` e `runs_yolo26m_stage1/2` em `/content/`. O fluxo original usa `RUN_ID='yolo26m-001'`. Abra no Colab em sessão limpa, envie `dataset_v0.zip` e escolha o fluxo antes de executar. As limitações de recortes, seleção de checkpoints e avaliação integrada da origem permanecem documentadas. Validação local apenas de estrutura/sintaxe; execução Colab pendente. Este arquivo também usa Git LFS.

## Fonte da verdade

O notebook canônico é [`notebooks/yolo11_omr_pipeline.ipynb`](notebooks/yolo11_omr_pipeline.ipynb), atualizado com a cópia integral de `yolo11_omr_pipeline-2.ipynb` fornecida em 2026-11-19. Código, markdown e saídas foram preservados sem alterações. SHA-256: `2b0c894495785c9021e843731bf05b558ae18293f0ef0c634f62b75442f2bdb6`.

Esta versão contém o fluxo original de cinco classes e, depois, um fluxo de dois estágios: localização de `question` na página e detecção de `option`/`response` nos recortes. O segundo estágio tem treino inicial e treino otimizado alternativos. Escolha o fluxo e as células antes de executar; executar tudo também dispara a busca e os treinos do fluxo original. As instruções de caminhos no markdown do notebook ainda mencionam Drive, mas o código usa `/content/`.

O arquivo registra uma execução parcial do segundo estágio otimizado em T4, interrompida na saída da época 50/200. Isso não comprova conclusão nem qualidade do pipeline integrado. A [avaliação de migração para YOLO26s](../docs/mlops/001-yolo11-omr/yolo26s-assessment.md) descreve esforço e pendências; a arquitetura oficial continua YOLO11m.

## Fluxo original de cinco classes

Abra `mlops/notebooks/yolo11_omr_pipeline.ipynb` no Google Colab. Não é necessário clonar o repositório. Envie manualmente `dataset_v0.zip` para `/content/` no Colab. O notebook extrai o ZIP e espera a pasta `/content/dataset_v0`. Ajuste `RUN_ID` e execute as células em ordem. GPU é recomendada; CPU é suportada com batch pequeno, sem promessa de duração prática.

O notebook usa cinco classes e preserva train/valid/test. Busca 10 configurações por até 50 épocas e treina a melhor configuração por até 150 épocas. O teste é reservado para avaliação final. Arquivos vazios são negativos válidos.

Os resultados ficam em `/content/runs/RUN_ID`: pesos em final/weights, hiperparâmetros em search, configuração, ambiente e métricas. Ative RESUME_SEARCH para recuperar o histórico concluído e RESUME_FINAL para retomar last.pt. Não altere dados nem configuração durante retomada. Uma tentativa interrompida da busca pode ser refeita.

Baixe os artefatos antes de encerrar o runtime do Colab; mantenha pesos e dados fora do Git. Não há ONNX, OCR ou integração com correção de provas. A verificação operacional de busca e retomada no Colab está pendente. Não há comprovação de isolamento por prova de origem sem manifesto.

O notebook oficial inclui saídas do Colab e é armazenado integralmente com Git LFS. Em um clone, use `git lfs pull` para obter o arquivo.

## Fluxo de dois estágios

Depois do fluxo original, as células preparam `/content/dataset_stage1` (uma classe: `question`) e `/content/dataset_stage2` (duas classes: `option`, `response`), preservando train/valid/test. O estágio 1 treina YOLO11m em 1024 por até 150 épocas; o estágio 2 oferece 50 épocas em 640 ou treino otimizado de até 200 épocas em 1280. Os resultados ficam em `/content/runs_stage1` e `/content/runs_stage2`, fora de `RUN_ID`.

A última célula visualiza métricas existentes e executa uma demonstração em um JPG aleatório do teste. A escolha de pesos usa ordenação textual de diretórios; confira os checkpoints antes de interpretar a saída. A demonstração não mede acerto de correção de provas, nem substitui avaliação quantitativa integrada. Consulte os limites e a validação pendente na spec.
