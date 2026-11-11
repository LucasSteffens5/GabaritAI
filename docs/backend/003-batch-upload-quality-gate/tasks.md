# Tarefas — Upload em Lote e Quality Gate de Imagens

**Spec:** [spec.md](spec.md)

## Tarefas

- [x] **B01 — Implementar o contrato e o Stub do Quality Gate**
  - **Status:** concluída
  - **Atende:** REQ-003, AC-003
  - **Depende de:** Nenhuma.
  - **Verificação:** TDD no contrato de avaliação, com aprovação sem marcador, quatro motivos, combinação ordenada, remoção de duplicatas, caminho no nome e rejeição do resultado com motivos repetidos.
  - **Resultado:** 8 casos paramétricos e o teste de contrato passaram em Compose.

- [x] **B02 — Receber o lote e persistir as fotos válidas**
  - **Status:** concluída
  - **Atende:** REQ-001, REQ-002, REQ-003, AC-001, AC-002
  - **Depende de:** B01.
  - **Verificação:** API para lote misto, lista desalinhada, lote sem entradas válidas, arquivo individual excedente, 20 fotos, corpo acima do limite global, rascunho, resposta após commit e compensação.
  - **Resultado:** O comando docker compose -p gabaritai-spec03 exec -T backend uv run pytest -q passou com 48 testes. O teste de commit simulado confirmou rollback e remoção do arquivo novo. O registro sintético e sua imagem continuaram disponíveis após reiniciar o backend isolado.

- [x] **B03 — Substituir e excluir submissões reprovadas**
  - **Status:** concluída
  - **Atende:** REQ-004, REQ-005, AC-004, AC-005
  - **Depende de:** B01.
  - **Verificação:** substituir por foto aprovada ou reprovada, rejeitar arquivo inválido e submissão inelegível, excluir, consultar imagem após as operações, validar preflight CORS, corpo excedente e duas substituições concorrentes.
  - **Resultado:** teste concorrente sincronizado confirmou respostas HTTP 200 e 409, uma única imagem vigente e compensação da imagem concorrente perdedora. O preflight local permite PATCH e DELETE.

- [x] **B04 — Validar compatibilidade e exportar OpenAPI**
  - **Status:** concluída
  - **Atende:** REQ-005, AC-005
  - **Depende de:** B02 e B03.
  - **Verificação:** pytest, Ruff, mypy e formatação em Compose. Confirmar POST unitário com estado inicial PENDING. Exportar OpenAPI duas vezes e comparar com o snapshot do front.
  - **Resultado:** 48 testes, Ruff, mypy e formatação passaram. As exportações OpenAPI foram idênticas e corresponderam ao arquivo front/openapi.json. Uma advertência de depreciação de starlette.testclient permanece no ambiente de testes.

## Observações

- As verificações foram executadas em gabaritai-spec03, com banco e storage descartáveis.
- **Branch:** feat/batch-upload-quality-gate.
