# Proveniência e motivos da leitura automática

- **ID:** BACKEND-008
- **Status:** concluída
- **Relacionadas:** [MLOPS-004](../../mlops/004-image-answer-fallback/spec.md) · [FRONT-007](../../front/007-reading-feedback/spec.md) · [BACKEND-007](../007-production-yolo-grading/spec.md)

## Objetivo

Persistir a origem da leitura e se o OCR foi executado em cada questão, para a fila de revisão e o espelho explicarem o resultado sem alterar decisões históricas.

## Contrato

- `suggestion_source` aceita `yolo_boxes`, `image_analysis` ou `null`.
- `ocr_was_run` aceita `true`, `false` ou `null`. `null` indica leitura histórica sem esse dado.
- Motivos de incerteza permanecem em português e identificam o problema observado: questão/alternativas cortadas, rótulos ilegíveis, ausência de marca, marcas múltiplas ou associação ambígua.
- O backend continua sendo responsável pela correção oficial e pela nota, sempre após decisão explícita do professor.

## Critérios de aceitação

- **AC-001** — Uma migração aditiva mantém intactos os registros e preenche as novas colunas históricas com `null`.
- **AC-002** — API de submissão, fila de revisão e espelho retornam origem e estado OCR quando disponíveis.
- **AC-003** — Respostas sem leitura segura não contêm alternativa sugerida e não alteram o cálculo da nota.
- **AC-004** — A confirmação humana e o cálculo final da nota continuam transacionais.
