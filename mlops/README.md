# MLOps — YOLO11m no Colab

Abra `mlops/notebooks/yolo11_omr_pipeline.ipynb` no Google Colab. Não é necessário clonar o repositório. Envie manualmente `dataset_v0.zip` para `/content/` no Colab. O notebook extrai o ZIP e espera a pasta `/content/dataset_v0`. Ajuste `RUN_ID` e execute as células em ordem. GPU é recomendada; CPU é suportada com batch pequeno, sem promessa de duração prática.

O notebook usa cinco classes e preserva train/valid/test. Busca 10 configurações por até 50 épocas e treina a melhor configuração por até 150 épocas. O teste é reservado para avaliação final. Arquivos vazios são negativos válidos.

Os resultados ficam em `/content/runs/RUN_ID`: pesos em final/weights, hiperparâmetros em search, configuração, ambiente e métricas. Ative RESUME_SEARCH para recuperar o histórico concluído e RESUME_FINAL para retomar last.pt. Não altere dados nem configuração durante retomada. Uma tentativa interrompida da busca pode ser refeita.

Baixe os artefatos antes de encerrar o runtime do Colab; mantenha pesos e dados fora do Git. Não há ONNX, OCR ou integração com correção de provas. A verificação operacional de busca e retomada no Colab está pendente. Não há comprovação de isolamento por prova de origem sem manifesto.

O notebook oficial inclui saídas do Colab e é armazenado integralmente com Git LFS. Em um clone, use `git lfs pull` para obter o arquivo.
