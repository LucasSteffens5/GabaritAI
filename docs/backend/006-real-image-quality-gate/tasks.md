# Tarefas — Quality gate real no upload de fotos

**Spec:** [spec.md](spec.md)

## Tarefas

- [x] **B06-01 — Avaliar framing, iluminação, nitidez e geometria por pixels**
  - **Status:** concluída para os critérios sintéticos; medição das fotos rotuladas permanece em B06-03
  - **Atende:** REQ-001, REQ-002, REQ-003, AC-001, AC-003
  - **Depende de:** Nenhuma
  - **Verificação:** testes sintéticos pelo Compose para folha completa, corte, fundo escuro, sombra, rotação, perspectiva, desfoque, combinação de motivos e EXIF.
  - **Resultado:** OpenCV 4.14.0.94 fixado no lockfile e avisos/licenças do wheel registrados. Testes sintéticos cobrem os critérios; os quatro anexos retornaram `CROPPED` sem contorno confirmado.

- [x] **B06-02 — Aplicar o mesmo gate aos três caminhos de upload**
  - **Status:** concluída
  - **Atende:** contratos e integração, AC-004
  - **Depende de:** B06-01.
  - **Verificação:** POST unitário, POST em lote e PATCH de substituição pela API, incluindo lotes mistos, operação limitada, erro operacional, rollback e preservação da foto anterior.
  - **Resultado:** POST unitário, POST em lote e PATCH compartilham o serviço, executado em worker e limitado a uma avaliação simultânea por processo. Os testes HTTP cobrem lote misto, falha operacional, rollback, preservação da foto anterior e concorrência. Playwright com backend real cobriu triagem, instruções e reenvio para **Prontas para Correção**.

- [x] **B06-03 — Medir a versão entregue nas 17 fotos rotuladas**
  - **Status:** concluída; a versão entregue `opencv-quality-gate-4` foi medida antes do refinamento.
  - **Atende:** AC-005.
  - **Depende de:** B06-01.
  - **Verificação:** executar `opencv-quality-gate-4` via Compose nas 17 fotos privadas montadas somente para leitura, usando os rótulos `passa` e `nao passa` como esperado. Registrar por foto decisão e motivos na [tabela da spec](spec.md#resultados-b06-03-e-regressão-refinada). Manter as fotos e os caminhos locais fora do Git.
  - **Resultado:** versão 4 rejeitou todas as 17 com `CROPPED`: **5/5 falsas rejeições**, **0/12 falsos aceites**. A distribuição é documentada como regressão rotulada, não como estimativa independente.

- [x] **B06-04 — Executar verificações e atualizar o registro da entrega**
  - **Status:** concluída; aceite independente permanece em B06-06
  - **Atende:** AC-003, AC-004
  - **Depende de:** B06-02.
  - **Verificação:** `pytest`, Ruff, mypy, OpenAPI e suítes de teste, lint, typecheck, build e Playwright no Compose. Registrar resultados e limitações nesta spec e limpar recursos temporários criados pelo Compose depois do commit e PR.
  - **Resultado:** Compose: backend pytest 82 passed; Ruff format/check e mypy aprovados. Frontend Vitest 25 passed, typecheck, lint e build aprovados. Playwright com backend real 11 passed. OpenAPI e tipos TypeScript foram regenerados sem alteração do contrato. Um aviso de depreciação Starlette TestClient/httpx permanece. Commit `e281b89` enviado e [PR #8](https://github.com/LucasSteffens5/GabaritAI/pull/8) aberto em rascunho enquanto falta o conjunto reservado. Containers, redes e resultados temporários de Playwright foram removidos sem apagar volumes nomeados.

- [x] **B06-05 — Refinar enquadramento, perspectiva e legibilidade**
  - **Status:** concluída na versão candidata `opencv-quality-gate-5`; parâmetros congelados antes do aceite independente.
  - **Atende:** REQ-001 a REQ-003, AC-003 e AC-005.
  - **Depende de:** B06-03.
  - **Verificação:** criar pares sintéticos em que apenas um fator muda para cobrir margem inferior em branco versus alternativa cortada, perspectiva leve versus forte, sombra sobre texto versus margem, nitidez versus desfoque e mão sobre impressão versus margem. Usar as 17 fotos privadas e os quatro anexos montados somente para leitura. Repetir via Compose as medições de p95 e pico de RSS em CPU.
  - **Resultado:** regressão privada **17/17** (5 válidas aprovadas, 12 inválidas rejeitadas), **0 falsas rejeições** e **0 falsos aceites**. Os quatro anexos retornaram `CROPPED`. `pytest` do backend: **90 passed**; Ruff format/check e mypy aprovados; Playwright com API real: **11 passed**. Um teste inicial em volume E2E antigo falhou por schema desatualizado (`submissions.final_grade` ausente); o volume não foi apagado nem alterado no schema. A suíte passou ao usar banco SQLite temporário no container. Medições e versão v5 estão registradas na [spec](spec.md#refinamento-medido-opencv-quality-gate-5).
  - **Desempenho:** p95 individual **550,1 ms**, p95 do lote sequencial de 20 **8,84 s**, pico de RSS **172,7 MiB**, com análise máxima de 1200 × 1200 em CPU. Resultados obtidos ao reciclar as 17 imagens rotuladas; não equivalem ao aceite independente.

- [ ] **B06-06 — Validar o refinamento em conjunto independente**
  - **Status:** pendente.
  - **Atende:** AC-002.
  - **Depende de:** B06-05.
  - **Verificação:** reservar fotos rotuladas independentes das 17 referências, agrupadas por folha e sessão de captura, e usar os parâmetros congelados da versão 5. Exigir aprovação de pelo menos 95% das fotos válidas e rejeição de todos os casos com perda de conteúdo. Registrar denominadores, falsos aceites, falsas rejeições e códigos retornados. Se houver nova calibração após o ensaio, reservar outro conjunto independente para o próximo aceite.
  - **Resultado atual:** pendente por ausência do conjunto independente. Manter o [PR #8](https://github.com/LucasSteffens5/GabaritAI/pull/8) em rascunho até concluir este aceite.
