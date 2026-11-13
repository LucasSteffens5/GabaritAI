# Tarefas — Spec 07 · Pipeline de treinamento YOLO11 para OMR

**Spec** [MLOPS-001](spec.md)

O PR entrega a implementação e as verificações automatizadas. A execução manual no Colab, a revisão humana das amostras e os resultados do dataset real são feitos pelo responsável após o merge e não bloqueiam esta entrega. Atualize as evidências operacionais abaixo quando essa execução ocorrer.

## Tarefas

- [x] **T001 — Validar o dataset YOLO e os splits**
  - **Status** implementação concluída; dataset real pendente no pós-merge
  - **Atende** REQ-001, AC-001
  - **Depende de** Nenhuma
  - **Evidência automatizada do PR** Testes sintéticos cobrem imagens e inventário, rótulos ausentes ou inválidos, negativos declarados, cobertura, vazamento por grupo, fingerprint e divisão determinística. A auditoria produz contagens, splits e amostras com caixas.
  - **Evidência pós-merge** Executar com o dataset autorizado, registrar a distribuição observada e revisar as amostras de `train` e `val`.
  - **Resultado** Implementação versionada; registrar o hash e o relatório do dataset após a inspeção manual.

- [x] **T002 — Preparar o ambiente Colab e a entrada do pipeline**
  - **Status** implementação concluída; execução manual pós-merge
  - **Atende** REQ-002, AC-002
  - **Depende de** T001
  - **Evidência automatizada do PR** Notebook válido com revisão explícita do repositório, instalação de dependências fixadas e etapas separadas; testes sintéticos executados pela CI.
  - **Evidência pós-merge** O responsável seleciona Python 3, G4, RAM alta e runtime mais recente, confirma GPU/CUDA, Drive e caminho de sanidade em CPU. A confirmação manual não bloqueia o merge.
  - **Resultado** Notebook e instruções estão no PR; registrar hardware e versões da sessão após a execução.

- [x] **T003 — Implementar treino e retomada por checkpoint**
  - **Status** implementação concluída; ensaio de uma época no Colab pós-merge
  - **Atende** REQ-003, AC-003
  - **Depende de** T001 e T002
  - **Evidência automatizada do PR** Testes sintéticos verificam snapshots, hash íntegro, retomada compatível e rejeição de checkpoint corrompido, dataset ou configuração incompatível. O notebook oferece uma execução curta opcional com dados sintéticos.
  - **Evidência pós-merge** Inspecionar transformações com `response`, interromper a rodada curta após uma época salva e retomar da seguinte no Colab.
  - **Resultado** Registrar o resultado da retomada manual quando executada; não é gate do PR.

- [ ] **T004 — Comparar os modelos e congelar os gates**
  - **Status** implementação entregue; seleção e gates dependem da validação pós-merge
  - **Atende** REQ-004, AC-004
  - **Depende de** T003
  - **Evidência do pipeline** Notebook e CLI treinam `yolo11n.pt` e `yolo11s.pt` no mesmo split, registram métricas por classe e permitem congelar modelo, hashes, limiar, gates e tolerâncias.
  - **Evidência pós-merge** Comparar os resultados em `val`, escolher candidato e registrar limiares aprovados antes de abrir `test`.
  - **Resultado** A preencher com dataset autorizado e gates aprovados.

- [ ] **T005 — Avaliar o teste reservado e validar o pacote**
  - **Status** implementação entregue; avaliação e aceite dependem do dataset pós-merge
  - **Atende** REQ-005, AC-005
  - **Depende de** T004
  - **Evidência do pipeline** Testes cobrem o bloqueio de release reprovada e o NMS entre classes; CLI implementa avaliação congelada, exportação estática, paridade, benchmark CPU e metadados.
  - **Evidência pós-merge** Avaliar `test`, registrar gates, latência, memória e paridade. Publicar os três artefatos no Drive privado somente se os critérios passarem.
  - **Resultado** A preencher após a avaliação reservada e a revisão de licença.

- [ ] **T006 — Registrar resultados e procedimento de reprodução**
  - **Status** instruções implementadas; registro da execução pendente
  - **Atende** REQ-006, AC-006
  - **Depende de** T005
  - **Evidência do PR** `mlops/README.md` e notebook descrevem acesso autorizado, revisão do código, reprodução, retomada e interpretação dos relatórios. Dados e pesos permanecem fora do Git.
  - **Evidência pós-merge** Registrar o SHA do código, hardware, versões, comandos, licença, relatórios e verificações pendentes da execução real.
  - **Resultado** A preencher com a execução Colab concluída.
