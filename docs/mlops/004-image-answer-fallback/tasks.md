# Tarefas — MLOPS-004

- [x] **T001 — Preservar a reprodução local da falha**
  - Guardar a foto autorizada em `artifacts/local-regression/reference.png`, coberta pelo `.gitignore`.
  - Registrar o resultado atual com os pesos CPU reais: as questões 34 e 35 não recebiam caixas de alternativa e o OCR não era chamado.
- [x] **T002 — Implementar segmentação, OCR e análise de tinta em CPU**
  - Detectar grupos verticais regulares, validar a sequência de rótulos e comparar componentes conectados entre linhas.
  - Preservar revisão humana e evitar sugestão quando qualquer etapa for ambígua.
- [x] **T003 — Cobrir casos de linhas incompletas e marcação ambígua**
  - Acrescentar verificações sintéticas para sequência, corte, marca ausente e marca múltipla.
- [x] **T004 — Validar a regressão com os modelos reais**
  - Compose, CPU: a foto real produziu B e E em `image_analysis`, com OCR executado nas duas questões.
  - Fluxo completo em banco Compose isolado: upload aceito, trabalho `COMPLETED`, revisão humana confirmada e nota oficial `10,0`.
- [x] **T005 — Avaliar conjunto rotulado independente**
  - Calibração em `valid`: 9 sugestões certas, 0 erradas, revisão manual de 91,59%, média 1,963 s e p95 5,703 s por questão.
  - Avaliação única após congelar a rotina em `test`: 10 sugestões certas, 0 erradas, revisão manual de 91,15%, média 2,037 s e p95 5,734 s por questão.
- [x] **T006 — Documentar resultado e liberação**
  - Aprovado para correção assistida com confirmação humana: nenhuma sugestão errada observada nos dois splits; aproximadamente 10% das questões respondíveis do split final receberam sugestão automática. Essa cobertura não deve ser confundida com correção autônoma.
  - Suite Compose de inferência CPU: 44 testes aprovados; o teste do split `test` foi deliberadamente excluído da execução repetida após sua avaliação final única.
