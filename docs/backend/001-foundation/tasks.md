# Tarefas — Fundação, Banco de Dados e Arquitetura Base

**Spec:** [spec.md](spec.md)

Execução em Docker Compose. Status e resultados abaixo refletem comandos já executados; a lista não inclui inferência real de IA, PostgreSQL ou bucket.

## Tarefas

- [x] **T001 — Configurar base Docker, Python e ferramentas**
  - **Status:** concluída
  - **Atende:** REQ-001, REQ-008, REQ-009, AC-008, AC-009
  - **Depende de:** Nenhuma
  - **Verificação:** Definir estrutura, Dockerfile Linux, Compose, configuração validada, versões/uv.lock e comandos de pytest, Ruff e mypy; conferir bind interno 0.0.0.0, porta host 127.0.0.1 e exclusão de banco/imagens/segredos do Git.
  - **Resultado:** `docker compose config --quiet` e `docker compose build` passaram. Imagens Python 3.12/uv e portas host com bind em `127.0.0.1`; nenhum runtime instalado no host. `backend/.dockerignore`, `uv.lock` e volume de dados criados.

- [x] **T002 — Criar schema e migração inicial**
  - **Status:** concluída
  - **Atende:** REQ-002, REQ-009, AC-001, AC-009
  - **Depende de:** T001
  - **Verificação:** Aplicar upgrade em SQLite temporário vazio; testar FKs em cada conexão, enums, limites, unicidade, JSON, UTC, rollback e reconexão. Registrar red/green/refactor.
  - **Resultado:** `test_migration_upgrade_downgrade_and_upgrade_again` passou em SQLite temporário: upgrade, FKs, constraints/índice, downgrade e novo upgrade. CHECKs rejeitam flags booleanas fora de 0/1 e estados incompatíveis com motivos de falha/incerteza. SQLite mantém FKs habilitadas por conexão da aplicação.

- [x] **T003 — Implementar rascunho e publicação**
  - **Status:** concluída
  - **Atende:** REQ-003, REQ-009, AC-002, AC-009
  - **Depende de:** T002
  - **Verificação:** Com TDD, cobrir conjunto parcial/vazio, duplicatas, números inválidos, opções 2/26 e alternativa Z; verificar substituição atômica, publicação incompleta, imutabilidade e republicação sem mudar timestamps.
  - **Resultado:** Testes verificam conjunto parcial, rejeição de publicação incompleta, alternativas A–Z, opções customizadas, substituição inválida sem alterar o conjunto anterior, imutabilidade e republicação idempotente.

- [x] **T004 — Expor API de provas e contratos OpenAPI**
  - **Status:** concluída
  - **Atende:** REQ-004, REQ-009, AC-003, AC-009
  - **Depende de:** T003
  - **Verificação:** Testar endpoints, paginação estável, DTOs, campos desconhecidos, UUID inválido, 404/409/422 e envelope uniforme inclusive falha inesperada; exportar OpenAPI reproduzível com exemplos e erros. Registrar TDD.
  - **Resultado:** Testes de API cobrem DTOs, paginação, UUID, 404/409/413/415/422/500/503 e envelope com request ID. OpenAPI foi exportado pelo backend container; snapshot e tipos foram regenerados, com hashes estáveis na repetição.

- [x] **T005 — Implementar storage e API de submissões**
  - **Status:** concluída
  - **Atende:** REQ-005, REQ-006, REQ-009, AC-004, AC-005, AC-006, AC-009
  - **Depende de:** T004
  - **Verificação:** Com imagens sintéticas, testar upload, consultas e imagem; limites exatos/acima de bytes e pixels, MIME, corrupção, animação, traversal e escape por link. Testar falhas de disco/commit/compensação, estados pendentes e fechamento de recursos com TDD.
  - **Resultado:** Imagens sintéticas JPEG/PNG, byte-limite, pixel-limite, MIME incompatível, conteúdo corrompido, PNG animado, traversal e symlink foram cobertos. Upload persiste estados pendentes e serve a imagem por ID; falha de disco/commit remove temporários/arquivo e não grava submissão.

- [x] **T006 — Definir fronteiras tipadas de IA**
  - **Status:** concluída
  - **Atende:** REQ-007, REQ-009, AC-007, AC-009
  - **Depende de:** T003
  - **Verificação:** Definir Protocols e resultados sem framework de ML; com doubles e TDD testar versões, confiança não finita/fora da faixa, opções/questões inválidas e erros tipados. Confirmar que upload não chama IA nem fabrica avaliação.
  - **Resultado:** Protocols, entradas/resultados versionados e erros tipados implementados. Testes rejeitam motivo/status inválido, opção desconhecida, confiança NaN, infinita ou fora de 0–1. Upload não chama adaptador nem fabrica respostas/aprovação.

- [x] **T007 — Verificar integração e documentar operação local**
  - **Status:** concluída
  - **Atende:** REQ-008, REQ-009, AC-004, AC-006, AC-008, AC-009
  - **Depende de:** T005, T006
  - **Verificação:** Executar pytest, Ruff e mypy; verificar health/readiness em falha, reinício e recuperação da imagem. Documentar instalação, configuração, upgrade, backup conjunto, restauração isolada e reconciliação offline. Registrar comandos, resultados e limitações.
  - **Resultado:** `pytest`: 19 passed; Ruff format/check e mypy passaram. Health/readiness, restart, recuperação da imagem e restauração isolada exercitados. Comandos e reconciliação offline estão no README. Aviso remanescente: depreciação Starlette TestClient/httpx, sem falha de verificação.

- [x] **T008 — Verificar ciclo de vida Docker, isolamento e backup**
  - **Status:** concluída
  - **Atende:** REQ-010, AC-010
  - **Depende de:** T001, T007
  - **Verificação:** Validar `docker compose config`, build e health; migrar banco novo, recriar apenas containers preservando volume, executar testes com prefixo de projeto isolado e exercitar backup/restauração em volume separado. Confirmar que nenhuma instrução remove volume de desenvolvimento.
  - **Resultado:** Compose configurado e imagens construídas. Banco vazio migrado em projeto dedicado; recriação forçada do backend preservou prova, submissão e PNG. Backup foi restaurado em volume separado e os três recursos responderam pela API; volumes não foram apagados.

## Registro TDD e comandos

- **Schema SQLite:** red mostrou que SQLite aceitava `is_custom_options = 2`; green adicionou CHECKs para booleans e consistência de estados; refactor registrou os mesmos constraints em metadata e migration e verificou downgrade/upgrade. O teste também exercita FKs em `make_engine`.
- **Limites, publicação e upload:** testes de comportamento exercitam limites e falhas de transação com dados sintéticos; a suíte completa terminou verde.
- Execução final dentro de containers: `docker compose run --rm --no-deps backend uv run pytest` (19 passed), `ruff format --check`, `ruff check` e `mypy src/gabaritai` (aprovados).

## Referências entre áreas

- [Spec do front](../../front/001-foundation/spec.md) e [tarefas do front](../../front/001-foundation/tasks.md). Referências externas usam prefixo de área; IDs locais referem-se à spec acima.
