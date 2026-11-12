# Tarefas — Quality gate real no upload de fotos

**Spec:** [spec.md](spec.md)

## Tarefas

- [x] **B06-01 — Avaliar framing, iluminação, nitidez e geometria por pixels**
  - **Status:** concluída para os critérios sintéticos; calibração reservada permanece em B06-03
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

- [ ] **B06-03 — Validar limiares e desempenho no conjunto reservado**
  - **Status:** pendente; precisa de conjunto rotulado independente por folha e sessão
  - **Atende:** AC-001, AC-002
  - **Depende de:** B06-01.
  - **Verificação:** usar dados privados fora do Git. Registrar os limites calibrados e, no conjunto reservado, a rejeição dos quatro anexos e dos cortes de conteúdo, aceitação de ao menos 95% das fotos válidas, latência p95 e pico de memória em CPU para foto individual e lote de 20.
  - **Resultado:** os quatro anexos foram reprovados como `CROPPED`. A amostra local sem rótulos teve 1 aprovação e 38 reprovações por `CROPPED`, portanto não serve para estimar a taxa de aceitação válida. Benchmark em CPU: p95 individual 291,8 ms; p95 do lote de 20 8,02 s (20 repetições); pico RSS 150,4 MiB. A meta de 95% e os cortes no conjunto reservado não foram confirmados.

- [x] **B06-04 — Executar verificações e atualizar o registro da entrega**
  - **Status:** concluída; AC-002 permanece separado em B06-03
  - **Atende:** AC-003, AC-004
  - **Depende de:** B06-02.
  - **Verificação:** `pytest`, Ruff, mypy, OpenAPI e suítes de teste, lint, typecheck, build e Playwright no Compose. Registrar resultados e limitações nesta spec e limpar recursos temporários criados pelo Compose depois do commit e PR.
  - **Resultado:** Compose: backend pytest 82 passed; Ruff format/check e mypy aprovados. Frontend Vitest 25 passed, typecheck, lint e build aprovados. Playwright com backend real 11 passed. OpenAPI e tipos TypeScript foram regenerados sem alteração do contrato. Um aviso de depreciação Starlette TestClient/httpx permanece. Commit `e281b89` enviado e [PR #8](https://github.com/LucasSteffens5/GabaritAI/pull/8) aberto em rascunho enquanto falta o conjunto reservado. Containers, redes e resultados temporários de Playwright foram removidos sem apagar volumes nomeados.
