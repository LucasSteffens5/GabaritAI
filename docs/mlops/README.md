# MLOps

- [MLOPS-001 — Notebook autossuficiente YOLO26m](001-yolo26-omr/spec.md): notebook de Colab implementado; treino e avaliação reais pendentes.
- [MLOPS-002 — Treinamento reproduzível Colab e GPU local](002-dual-runtime-training/spec.md): pipeline compartilhada YOLO26m; validações locais sintéticas concluídas; treino com dataset e runtime Colab/Drive pendentes.
- [MLOPS-003 — Servir YOLO e OCR na aplicação](003-production-inference/spec.md): concluída; serviço Docker carrega o par selecionado, valida as classes, usa OCR Latin fixo em CPU para ler letras de alternativas e atende imagens submetidas.
- [MLOPS-004 — Fallback de leitura pela imagem](004-image-answer-fallback/spec.md): rotina implementada; revisão humana permanece obrigatória.
- [MLOPS-005 — Numeração impressa e folhas em duas colunas](005-printed-question-mapping/spec.md): implementada com os pesos atuais; cobertura do holdout abaixo do limite e sugestões desativadas por padrão. [Resultados](005-printed-question-mapping/evaluation.md).
