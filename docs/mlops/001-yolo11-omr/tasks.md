# Tarefas — Spec 07 · Pipeline de treinamento YOLO11 para OMR

**Spec** [MLOPS-001](spec.md)

## Tarefas

- [ ] **T001 — Validar o dataset YOLO e os splits**
  - **Status** pendente
  - **Atende** REQ-001, AC-001
  - **Depende de** Nenhuma
  - **Verificação** Executar testes sintéticos para imagens corrompidas, rótulos ausentes, classes e caixas inválidas, negativos declarados, vazamento por origem e duplicatas e falta de cobertura. Repetir a divisão com a mesma seed e conferir que os manifestos coincidem. Com o dataset autorizado, registrar a distribuição e revisar amostras de `train` e `val` com as caixas desenhadas.
  - **Resultado** A preencher ao concluir.

- [ ] **T002 — Preparar o ambiente Colab e a entrada do pipeline**
  - **Status** pendente
  - **Atende** REQ-002, AC-002
  - **Depende de** T001
  - **Verificação** Preparar o notebook e `mlops/train_omr_yolo11.py` com dependências fixadas e parâmetros explícitos para dados, execução e dispositivo. Em sessão limpa do Colab, registrar a GPU atribuída, verificar CUDA e acesso ao Drive e executar uma rodada curta com dados sintéticos. Em CPU, verificar o validador e uma inferência de sanidade.
  - **Resultado** A preencher ao concluir.

- [ ] **T003 — Implementar treino e retomada por checkpoint**
  - **Status** pendente
  - **Atende** REQ-003, AC-003
  - **Depende de** T001 e T002
  - **Verificação** Conferir os parâmetros efetivos e a inspeção visual de caixas transformadas com `response`. Interromper uma execução curta após salvar uma época, iniciar nova sessão e demonstrar retomada da época seguinte. Exercitar falha de integridade e configuração incompatível, preservando os checkpoints existentes.
  - **Resultado** A preencher ao concluir.

- [ ] **T004 — Comparar os modelos e congelar os gates**
  - **Status** pendente
  - **Atende** REQ-004, AC-004
  - **Depende de** T003
  - **Verificação** Comparar `yolo11n.pt` e `yolo11s.pt` com métricas por classe no mesmo `val`. Avaliar candidatos opcionais pelo mesmo protocolo. Registrar a seleção, o hash dos pesos, os gates aprovados, o limiar de confiança e as tolerâncias de paridade antes de avaliar `test`.
  - **Resultado** A preencher ao concluir.

- [ ] **T005 — Avaliar o teste reservado e validar o pacote**
  - **Status** pendente
  - **Atende** REQ-005, AC-005
  - **Depende de** T004
  - **Verificação** Avaliar o candidato congelado no teste reservado, registrar o resultado de cada gate e medir latência p95 e pico de memória em CPU. Validar o contrato ONNX, a paridade e o NMS com caixas sobrepostas de classes iguais e distintas. Conferir o JSON e os hashes dos artefatos. Exercitar com dados sintéticos o bloqueio de uma release reprovada e liberar o pacote real somente após o aceite.
  - **Resultado** A preencher ao concluir.

- [ ] **T006 — Registrar resultados e procedimento de reprodução**
  - **Status** pendente
  - **Atende** REQ-006, AC-006
  - **Depende de** T005
  - **Verificação** Conferir se outra pessoa autorizada consegue localizar a revisão do código, o dataset, os artefatos e as instruções para repetir as etapas no Colab. Registrar hardware efetivo, dependências, comandos, licença aplicável e resultados das verificações. Identificar verificações pendentes e manter exemplos privados e pesos fora do Git.
  - **Resultado** A preencher ao concluir.
