# Tarefas — BACKEND-008

- [x] **T001 — Versionar origem e execução OCR por resposta**
  - Adicionar campos anuláveis e migration aditiva compatível com dados existentes.
- [x] **T002 — Expor proveniência nas respostas públicas**
  - Incluir os campos no detalhe da submissão, na fila de revisão e no espelho de resultados.
- [x] **T003 — Validar preservação histórica e fluxo de nota**
  - Migration validada em banco isolado e no banco local: os 18 envios existentes permaneceram registrados; origem/OCR históricos ficam nulos.
  - Suíte do backend: 93 testes passaram. Fluxo isolado com pesos reais concluiu upload, processamento, revisão e nota somente após decisões humanas.
