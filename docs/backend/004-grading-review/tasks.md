# Tarefas — Pipeline Stub de Correção e Revisão Manual de Incertezas

**Spec:** [spec.md](spec.md)

## Tarefas

- [x] **T001 — Migrar a persistência e atualizar os schemas de submissão**
  - **Status:** concluída
  - **Atende:** REQ-006, AC-005
  - **Depende de:** Nenhuma.
  - **Verificação:** Aplicar o upgrade Alembic em banco isolado com dados da Spec 03. Conferir registros, chaves e restrições, nota inicialmente nula e suporte aos dois valores especiais. Documentar backup e restauração conforme a Fundação.
  - **Resultado:** A revisão `8b0e29ad45f1` amplia `manual_override` e adiciona `final_grade`. O teste parte do banco da Spec 03, preserva registros e restrições, verifica valores 0 e 10, rejeita 10.01 e cobre downgrade seguido de novo upgrade. Backup e restauração usam os comandos da Fundação no README.

- [x] **T002 — Implementar o contrato e o Stub de correção**
  - **Status:** concluída
  - **Atende:** REQ-001, REQ-002, AC-001
  - **Depende de:** Nenhuma.
  - **Verificação:** Em TDD, cobrir os quatro resultados determinísticos, alternativas de 2 a 26 opções, retorno à letra A, limiar inclusivo em 0.70 para alta confiança e rejeição de leituras inconsistentes.
  - **Resultado:** `IGradingEngine` usa contrato de dados desacoplado do ORM. O Stub determinístico e os testes cobrem repetibilidade, alternativas de 2 e 26 letras e retorno à letra A. A fronteira de confiança verifica 0.69 e 0.70 e a validação rejeita saída incompleta.

- [x] **T003 — Processar o lote e consolidar submissões sem pendências**
  - **Status:** concluída
  - **Atende:** REQ-002, REQ-003, REQ-005, REQ-007, AC-001, AC-002
  - **Depende de:** T001 e T002.
  - **Verificação:** Em TDD, cobrir lote misto, lote vazio, prova em rascunho, contadores, cálculo da nota, retry, chamadas concorrentes e rollback após falha intermediária.
  - **Resultado:** Testes de rota cobrem lote misto, prova em rascunho, retry sem duplicação, execução sem elegíveis e rollback integral quando a segunda submissão retorna leitura inválida. Um teste SQLite com duas conexões concorrentes confirma que uma submissão é processada uma vez. A consolidação inclui teste de arredondamento decimal metade para cima.

- [x] **T004 — Consultar a fila e resolver respostas em transação**
  - **Status:** concluída
  - **Atende:** REQ-004, REQ-005, REQ-007, AC-003, AC-004
  - **Depende de:** T003.
  - **Verificação:** Em TDD, cobrir prioridade e desempates, imagem existente, contadores, validação de opções customizadas, BLANK e ANNULLED com zero, nota arredondada, fechamento independente por submissão, decisões concorrentes e reenvios.
  - **Resultado:** Testes verificam contagens, prioridade por confiança, desempate por data e ID, ordem das questões, imagem e opções customizadas. A API cobre decisões por letra, `BLANK`, `ANNULLED`, repetição idêntica, conflito de decisão e fechamento independente. O teste concorrente cobre a disputa entre decisões e fechamento da última pendência.

- [x] **T005 — Verificar o backend e publicar o contrato no snapshot local**
  - **Status:** concluída
  - **Atende:** REQ-006, REQ-007, AC-005
  - **Depende de:** T003 e T004.
  - **Verificação:** Executar pytest, Ruff, checagem de formatação e mypy em Compose conforme o README. Conferir preflight CORS, erros e persistência após reinício em ambiente isolado. Exportar OpenAPI duas vezes e comparar os snapshots antes de gerar os tipos do front.
  - **Resultado:** No Compose `gabaritai-spec04`: pytest **60 passed**; Ruff check, Ruff format e mypy aprovados. Preflight CORS retornou 200 para `http://localhost:5173`. Um registro sintético sobreviveu ao reinício do backend. O OpenAPI exportado duas vezes ficou estável (SHA-256 `69A1A19CA7733211697E84DCD8E9B67486EC6C6A724AD2A03DDDDF20835C89DB`) e os tipos do front foram regenerados. Pytest registrou um aviso de depreciação do TestClient/Starlette.
