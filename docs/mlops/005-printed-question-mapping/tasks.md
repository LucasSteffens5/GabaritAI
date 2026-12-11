# Tarefas — Numeração impressa e leitura em duas colunas

- [x] Reproduzir a parada prematura de leitura com a fotografia de duas colunas.
- [x] Implementar leitura de número impresso por caixa com OCR CPU e associação única.
- [x] Processar regiões válidas independentemente quando faltarem outras caixas.
- [x] Alinhar marcas pela linha de início da opção; preservar fallback de tinta e validação de sequência.
- [x] Persistir coordenadas normalizadas e motivos de associação/leitura.
- [x] Inspecionar qualitativamente as 34 fotos de `valid-ia`; não usar imagens sem rótulo para métricas de acerto.
- [x] Medir uma vez no holdout separado por prova/origem e aplicar os limites de 85% e 98%.
- [x] Desativar sugestões automáticas porque a cobertura falhou e documentar métricas e limitações.
- [x] Executar smoke test real em duas colunas; quando a numeração não for lida com confiança, manter a questão pendente e oferecer as regiões para vínculo manual.
