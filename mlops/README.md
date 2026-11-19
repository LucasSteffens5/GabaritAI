# MLOps — YOLO11m no Colab

Abra `mlops/notebooks/yolo11_omr_pipeline.ipynb` no Google Colab. Não é necessário clonar o repositório. Envie manualmente a pasta dataset_v0 ao Drive, ajuste DATASET e RUN_ID e execute as células em ordem. GPU é recomendada; CPU é suportada com batch pequeno, sem promessa de duração prática.

O notebook usa cinco classes e preserva train/valid/test. Busca 10 configurações por até 50 épocas e treina a melhor configuração por até 150 épocas. O teste é reservado para avaliação final. Arquivos vazios são negativos válidos.

Os resultados ficam em MyDrive/GabaritAI-OMR/runs/RUN_ID: pesos em final/weights, hiperparâmetros em search, configuração, ambiente e métricas. Ative RESUME_SEARCH para recuperar o histórico concluído e RESUME_FINAL para retomar last.pt. Não altere dados nem configuração durante retomada. Uma tentativa interrompida da busca pode ser refeita.

Transfira manualmente os artefatos; mantenha pesos e dados fora do Git. Não há ONNX, OCR ou integração com correção de provas. A verificação operacional de busca e retomada no Colab está pendente. Não há comprovação de isolamento por prova de origem sem manifesto.
