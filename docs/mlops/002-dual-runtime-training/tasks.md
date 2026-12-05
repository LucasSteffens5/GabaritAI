# Tarefas — Treinamento reproduzível Colab e GPU local

**Spec:** [spec.md](spec.md)

## Tarefas

- [x] **T001 — Definir contratos, configuração e orientações de MLOPS-002**
  - **Status:** concluida
  - **Atende:** REQ-001, REQ-002, REQ-006
  - **Depende de:** Nenhuma
  - **Verificação:** comparar a spec, os presets YAML e a CLI aos comandos e opções documentados.
  - **Resultado:** criada spec MLOPS-002, presets YOLO11m/YOLO26m e de busca/baseline; AGENTS e índices atualizados. Treinos permanecem pendentes.
- [x] **T002 — Validar dados e derivar estágios com transformações determinísticas**
  - **Status:** concluida
  - **Atende:** REQ-007, AC-001, AC-007
  - **Depende de:** T001
  - **Verificação:** executar testes sintéticos para negativos, pares, classes, caixas parciais, recortes e hash.
  - **Resultado:** a suíte em Docker CPU passou: 22 testes. Casos sintéticos cobrem negativos, proveniência, classes/coordenadas inválidas, duplicatas, interseção/clipping, hashes independentes de caminho, preparação abandonada e resíduos.
- [x] **T003 — Treinar, avaliar e retomar pelo núcleo compartilhado**
  - **Status:** concluida para smoke sintético
  - **Atende:** REQ-001, REQ-002, REQ-004, REQ-006, AC-002, AC-008
  - **Depende de:** T002
  - **Verificação:** treino curto dos dois modelos, conferência de `last.pt`, retomada, relatório por classe e inferência CPU.
  - **Resultado:** YOLO11m e YOLO26m completaram 1 época sintética em cada estágio na RTX; ambos salvaram `best.pt`/`last.pt`. Avaliação por classe e inferência CPU stage2 passaram em YOLO11m. Uma execução destacada foi interrompida após época 1 e retomou da 2 até 5.
- [x] **T004 — Executar localmente com Docker Compose GPU e CPU**
  - **Status:** concluida para smoke sintético
  - **Atende:** REQ-003, REQ-004, AC-002, AC-003
  - **Depende de:** T003
  - **Verificação:** `docker compose ... validate`, treino destacado, fechamento do terminal, logs, parada, retomada e uso de memória na RTX 3060.
  - **Resultado:** Docker Desktop 4.90, engine Linux, RTX 3060 com 12.288 MiB, perfis GPU/CPU e job destacado foram exercitados. No fixture de 2 imagens por split e 1 época/estágio, duração por época (s) / pico de memória alocada (GB): YOLO11m stage1 11,82 / 2,64; stage2 9,50 / 4,42. YOLO26m stage1 13,45 / 2,99; stage2 10,50 / 5,06. A retomada local avançou da época 1 para 2–5 e logs foram consultados. Isso comprova execução técnica curta, não estabilidade prolongada nem capacidade do dataset real.
- [ ] **T005 — Persistir e retomar checkpoints no Colab/Drive**
  - **Status:** pendente
  - **Atende:** REQ-005, AC-004, AC-006
  - **Depende de:** T003
  - **Verificação:** salvar uma época, interromper runtime e verificar retomada em novo runtime e checksum da geração.
  - **Resultado:** callback, geração verificada e restauração passaram nos testes sintéticos; interrupção real no Colab e I/O do Google Drive pendentes.
- [ ] **T006 — Transferir execução entre ambientes**
  - **Status:** em-andamento
  - **Atende:** REQ-005, AC-005, AC-006
  - **Depende de:** T003, T005
  - **Verificação:** exportar/importar bundle nas duas direções e confirmar continuação do estado do otimizador.
  - **Resultado:** pacote ZIP com manifestos/checksums e round-trip sintético passou; transferência e retomada reais Colab↔local pendentes.
- [ ] **T007 — Adicionar verificações sintéticas contínuas**
  - **Status:** implementação e verificações locais concluídas; CI remota pendente
  - **Atende:** AC-007
  - **Depende de:** T002
  - **Verificação:** workflow instala dependências pequenas e executa `pytest mlops/pipeline/tests`; validação existente mantém JSON/sintaxe dos notebooks.
  - **Resultado:** job atualizado; 22 testes passaram em Docker CPU e os três notebooks passaram na checagem JSON/sintaxe em container. GitHub Actions ainda não foi executado nesta revisão.
- [ ] **T008 — Validar fluxo completo e registrar evidências**
  - **Status:** pendente
  - **Atende:** AC-001, AC-002, AC-003, AC-004, AC-005, AC-008
  - **Depende de:** T004, T005, T006, T007
  - **Verificação:** registrar SHA de código, versão de dependências, dataset/hash, GPU, duração, pico VRAM, métricas, retenção do checkpoint e limitações.
  - **Resultado:** nenhum treino foi iniciado e não há dataset em `mlops/`; validação de sessão Colab/Drive e evidências de qualidade permanecem pendentes.
