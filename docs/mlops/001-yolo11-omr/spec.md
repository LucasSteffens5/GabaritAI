# Spec 07 — Pipeline de treinamento YOLO11 para OMR

- **ID** MLOPS-001
- **Status** rascunho
- **Responsável** MLOps
- **Última atualização** 2026-11-13
- **Relacionadas** [BACKEND-004 — Correção e revisão manual](../../backend/004-grading-review/spec.md) · [BACKEND-006 — Triagem de fotos](../../backend/006-real-image-quality-gate/spec.md)

## Objetivo

Treinar, avaliar e exportar no Google Colab um detector YOLO11 que localize enunciados, blocos de alternativas, alternativas individuais e marcações dos alunos em fotos de provas. Entregar um pacote versionado com evidência de desempenho em dados reservados e um contrato de inferência para uma integração futura.

## Problema

A correção atual usa um stub de leitura. A triagem de upload avalia a qualidade da foto, enquanto a detecção de alternativas e marcações exige outro contrato. Uma marca pode ocupar poucos pixels, e sua interpretação depende da posição em relação às alternativas e ao bloco da questão.

## Escopo

- Validar um dataset YOLO já anotado e separar ou auditar os conjuntos por origem.
- Preparar um notebook Colab que chame o script tipado `mlops/train_omr_yolo11.py`. Manter no código reutilizável a validação dos dados, o treino, a retomada, a avaliação e a exportação.
- Comparar um baseline com o candidato, calibrar os critérios na validação e avaliar o candidato congelado no teste reservado antes de liberar os artefatos.

## Fora de escopo

- Aquisição e anotação das fotos, OCR, identificação do número ou da letra das alternativas, associação operacional entre caixas, integração com a API, alterações na triagem ou na revisão manual e cálculo de notas.

## Requisitos

- **REQ-001 — Dados.** Validar classes, imagens, rótulos e procedência. Auditar a cobertura das classes e o isolamento entre conjuntos antes do treino. Gerar uma amostra visual de treino e validação com caixas rotuladas.
- **REQ-002 — Ambiente.** Executar o pipeline no Colab, com dependências fixadas, preflight do ambiente e caminho em CPU para validação dos dados e sanidade da inferência.
- **REQ-003 — Treino e retomada.** Aplicar os parâmetros da spec, preservar a orientação e a hierarquia das caixas e salvar checkpoints retomáveis no Drive.
- **REQ-004 — Validação.** Comparar os candidatos com o baseline no mesmo split. Aprovar e congelar a configuração, o limiar de confiança e os gates por classe antes de acessar o teste reservado para avaliação.
- **REQ-005 — Aceite e exportação.** Avaliar o candidato congelado e liberar o pacote somente quando cumprir os gates, a sanidade do NMS e a paridade de inferência em CPU.
- **REQ-006 — Rastreabilidade.** Registrar versões, parâmetros, métricas, limitações de reprodutibilidade e acesso autorizado ao dataset e aos artefatos.

## Contratos e interfaces

### Dataset YOLO

| ID | Classe | Anotação |
| --- | --- | --- |
| `0` | `option` | Retângulo da linha individual de uma alternativa, incluindo a letra e o texto. |
| `1` | `question` | Retângulo do enunciado, incluindo seu número quando visível. |
| `2` | `question_options` | Bloco que delimita as alternativas da questão. |
| `3` | `response` | Caixa justa da marcação visível do aluno, como um X sobre a letra. |

O enunciado e o bloco pertencem à mesma questão. As caixas `option` ficam dentro de `question_options` e normalmente se empilham verticalmente. Uma `response` deve ficar dentro da alternativa que marcou e do bloco correspondente. Marcas entre alternativas, múltiplas marcações ou regiões ilegíveis devem seguir as convenções do manifesto de anotação. Registrar casos ambíguos na inspeção e encaminhá-los à revisão humana na integração futura.

O `data.yaml` usado no treino deve declarar a raiz `path`, os caminhos `train`, `val` e `test` relativos à raiz e `names` com as quatro classes na ordem da tabela. Cada imagem deve ter um rótulo correspondente em `labels/`, com o mesmo caminho relativo e extensão `.txt`. Cada linha contém `class_id x_center y_center width height`. Exigir IDs inteiros de `0` a `3`, valores finitos em `[0, 1]`, largura e altura positivas e as quatro bordas da caixa dentro da imagem. Rejeitar arquivos corrompidos e pares ausentes. Rótulo vazio exige que o manifesto identifique a imagem como negativo intencional. A ausência de `response` em uma prova sem marcações ainda permite rótulos das outras classes.

O manifesto deve registrar versão, origem, licença ou autorização de uso, critérios de anotação e identificadores de prova de origem, folha, sessão de captura e parentesco de recortes ou variações. Manter no mesmo grupo amostras conectadas por qualquer um desses vínculos ou por duplicatas. Auditar a interseção de grupos e hashes de imagens entre os splits. Se os splits forem entregues, preservar a divisão após a auditoria. Se faltarem, gerar a divisão por grupo com `seed=42` e proporção-alvo `70/15/15` de imagens para `train`, `val` e `test`. Registrar as contagens reais por split, classe e grupo. Se a separação ou a cobertura das quatro classes for inviável, devolver um diagnóstico e aguardar dados suficientes. A auditoria inicial pode verificar a integridade e as contagens do teste. Usar `train` para ajustes de treino e `val` para inspeção, seleção e calibração.

### Ambiente Colab e checkpoints

Selecionar **Python 3, GPU G4, RAM alta e runtime “Mais recente”** para o treino completo. A G4 do Colab usa uma NVIDIA RTX PRO 6000 Blackwell com 96 GB de VRAM. Se a sessão não fornecer G4, usar A100, L4 ou T4, nessa ordem de preferência. Confirmar GPU, VRAM e CUDA com `nvidia-smi` e uma operação PyTorch antes do treino. Executar uma rodada curta para ajustar o batch à memória disponível, preservando a resolução do experimento. Em CPU, o fluxo deve validar dados e executar a sanidade da inferência. Registrar as versões reais de Python, PyTorch, Ultralytics, CUDA quando aplicável e dependências de exportação, além do hardware, batch e configuração efetivos. [Notas de versão do Colab](https://colab.research.google.com/notebooks/relnotes.ipynb) · [Especificação da G4](https://docs.cloud.google.com/compute/docs/accelerator-optimized-machines) · [Limites do Colab](https://research.google.com/colaboratory/faq.html?hl=pt-BR) · [Versões de runtime](https://research.google.com/colaboratory/runtime-version-faq.html)

Montar o Drive privado, copiar o dataset versionado para o disco da sessão e treinar a partir da cópia. Separar as pastas de execuções e releases por identificador. Ao concluir cada época, persistir `last.pt`, o melhor `best.pt` disponível e o registro da execução. Confirmar a integridade da cópia antes de substituir o último checkpoint íntegro. Ao reconectar, retomar a execução selecionada pelo `last.pt` quando houver hash válido, estado de otimização retomável e correspondência da versão do dataset, da configuração e das dependências. Se houver arquivo corrompido ou incompatível, informar a causa e preservar os arquivos existentes. Se a execução já terminou, usar o `best.pt` salvo para a avaliação. [Retomada no Ultralytics](https://docs.ultralytics.com/modes/train/#resuming-interrupted-trainings)

### Configuração de treinamento

| Grupo | Valores | Justificativa |
| --- | --- | --- |
| Pesos iniciais | `yolo11s.pt`; baseline `yolo11n.pt`; candidato opcional `yolo11m.pt` | Medir o ganho do modelo inicial frente ao menor no mesmo split. |
| Resolução | `imgsz=1024`, `rect=True`; comparar `1280` na validação | Preservar detalhe das marcações pequenas e reduzir padding em páginas retangulares no treino. |
| Reprodutibilidade | `seed=42`, `deterministic=True` | Registrar também as diferenças de hardware e bibliotecas que podem afetar a repetição. |
| Otimização | `optimizer=AdamW`, `lr0=0.001`, `lrf=0.01`, `cos_lr=True` | Iniciar o fine-tuning com decaimento cosseno da taxa de aprendizagem. |
| Pesos da perda | `box=8.5`, `cls=0.5`, `dfl=1.5` | Priorizar a localização das caixas e medir o efeito na validação. |
| Duração | `epochs=100`, `patience=25` | Limitar a execução e permitir parada antecipada pela validação. |
| Transformações desativadas | `fliplr=0.0`, `flipud=0.0`, `mosaic=0.0`, `mixup=0.0`, `cutmix=0.0`, `copy_paste=0.0` | Preservar a leitura e a composição da folha. `rect=True` também desativa Mosaic no Ultralytics. |
| Geometria de captura | `degrees=7.0`, `shear=2.0`, `perspective=0.0003`, `scale=0.2`, `translate=0.1` | Simular variações de enquadramento e ângulo. Inspecionar se as marcas pequenas continuam visíveis e alinhadas às caixas. |
| Cor e exposição | `hsv_h=0.01`, `hsv_s=0.5`, `hsv_v=0.4` | Simular variações de cor e iluminação de câmera. |

Aplicar as augmentations somente no treino. Comparar o baseline `yolo11n.pt` e `yolo11s.pt` a 1024 com o mesmo split e protocolo. Registrar a configuração efetiva de cada execução, incluindo diferenças de batch. Avaliar candidatos treinados a 1280 também na entrada fixa de 1024 usada para a liberação. [Treinamento Ultralytics](https://docs.ultralytics.com/modes/train/) · [Transformações do dataset](https://docs.ultralytics.com/reference/data/dataset/)

### Métricas e decisão de release

- Reportar AP50 e AP50–95 por classe e suas médias globais, mAP50 e mAP50–95. Calcular a curva Precision–Recall sem o corte operacional de confiança. Reportar também Precision, Recall, TP, FP e FN no ponto de operação escolhido, com pareamento um a um de caixas da mesma classe a IoU de pelo menos 0,50. Para `option`, informar o IoU mediano dos pares e a proporção de caixas anotadas que foram pareadas. Distinguir IoU de pareamento, IoU de NMS e limiar de confiança no relatório.
- Usar `val` para selecionar o candidato, calibrar `conf` e aprovar os mínimos de AP50 e AP50–95 por classe, Precision e Recall de `response` e IoU mediano de `option`. Registrar também as tolerâncias de paridade entre formatos. Congelar o hash do candidato, a versão do dataset, a configuração de inferência, os gates e as tolerâncias antes do teste reservado.
- Avaliar o candidato congelado em `test` com os mesmos parâmetros de inferência e registrar aprovação ou reprovação de cada gate. Se houver reprovação, manter a execução como experimental. Para um novo aceite após ajustes orientados por resultados do teste, reservar outro conjunto independente.
- Medir p95 da latência por imagem e pico de memória em CPU no Colab com ONNX Runtime, batch 1 e pré-processamento e pós-processamento incluídos no tempo. Registrar o ambiente, as contagens de aquecimento e medição e as condições do ensaio. Tratar baixa confiança, marcações concorrentes, associação espacial incerta ou imagem ilegível como situações de revisão humana para a futura integração. A confiança do detector representa a caixa detectada e não equivale à confiança de uma resposta corrigida.

### Pacote de modelo e inferência

Exportar o `best.pt` selecionado para `best.onnx` com `imgsz=1024`, `batch=1`, `simplify=True`, `dynamic=False`, `nms=False` e FP32. Validar o arquivo ONNX no ONNX Runtime em CPU e registrar seu opset. Copiar os dois artefatos e o `model_metadata.json` para a pasta versionada de release no Drive após o aceite. [Exportação Ultralytics](https://docs.ultralytics.com/modes/export/)

| Etapa | Contrato |
| --- | --- |
| Entrada | Aplicar orientação EXIF antes de preparar a imagem. Redimensionar com interpolação bilinear, preservando a proporção, e completar até `1024×1024` com letterbox centralizado de valor `114` por canal. Fornecer tensor `float32` em `NCHW`, forma `[1, 3, 1024, 1024]`, canais RGB e valores em `[0, 1]` pela divisão por 255. |
| Saída bruta | Tensor `[1, 8, N]`, com quatro canais `cx, cy, w, h` em pixels da entrada e quatro scores na ordem de `names`. Registrar no pacote os nomes e as formas observados no grafo exportado. |
| Pós-processamento | Selecionar a classe de maior score por candidato, filtrar pelo `conf` congelado, converter as caixas para `xyxy` e aplicar NMS externo por classe com `iou=0.55` e `agnostic_nms=False`. Inverter o padding e a escala do letterbox e limitar as caixas ao quadro da foto orientada. Registrar o limite de detecções usado no aceite e na inferência. |
| Paridade | Processar as mesmas imagens em PyTorch e ONNX com padding quadrado e o mesmo pós-processamento. Comparar classes, contagens, caixas e scores pelas tolerâncias congeladas. Verificar com caixas sintéticas que uma duplicata da mesma classe é suprimida e classes distintas sobrepostas acima de `0.55` são preservadas. |

O `model_metadata.json` deve registrar a versão do contrato, commit do código, versões do ambiente, identificadores da execução e do dataset, hash dos splits e dos pesos, modelo base, hardware, seed, resolução de treino e de exportação, mapeamento de classes, métricas e gates do teste, formato dos tensores e parâmetros de pré-processamento e inferência. Manter imagens, exemplos visuais privados e pesos no Drive com acesso autorizado. Registrar a licença aplicável antes de distribuir o pacote. [Licenciamento Ultralytics](https://www.ultralytics.com/license)

## Critérios de aceite

- **AC-001 — Dados auditáveis.** Com fixtures sintéticas, rejeitar imagens corrompidas, imagens ou rótulos sem correspondência, rótulos inválidos, vazamento entre grupos e falta de cobertura. Aceitar negativos declarados. Gerar o mesmo split em duas execuções com a mesma entrada e seed. Para o dataset autorizado, revisar as amostras visuais de `train` e `val` após o merge.
- **AC-002 — Ambiente utilizável.** O PR inclui o notebook com revisão explícita do repositório, dependências fixadas, preflight e caminho de sanidade em CPU, além de CI verde com testes sintéticos. A validação manual de Drive, GPU e sessão limpa do Colab é feita pelo responsável após o merge e não bloqueia o PR.
- **AC-003 — Treino retomável.** Os testes sintéticos cobrem snapshots de checkpoint, integridade e compatibilidade de dataset e configuração. Após o merge, o responsável pode executar a rodada curta no Colab, interromper depois de uma época salva e retomar; essa confirmação manual não bloqueia o PR.
- **AC-004 — Seleção rastreável.** O pipeline compara baseline e candidato em `val` e permite congelar hash, gates, tolerâncias e ponto de operação antes de abrir `test`. A seleção e os valores aprovados dependem do dataset autorizado e ficam para a execução pós-merge.
- **AC-005 — Pacote aprovado.** O pipeline aplica os gates congelados, mede CPU, verifica paridade e NMS por classe e só publica artefatos após aprovação. Teste reservado, qualidade empírica e publicação dependem da execução pós-merge; uma reprovação conserva o resultado na área experimental.
- **AC-006 — Reprodução documentada.** Registrar como obter código, dataset e pesos com acesso autorizado e como repetir as etapas no Colab. Anotar os comandos, versões, resultados e verificações pendentes. Usar TDD nas transformações determinísticas, validações e demais comportamentos automatizáveis do pipeline.

### Encerramento do PR e execução posterior

O PR pode ser revisado e mesclado quando o pipeline, notebook, dependências, instruções e testes sintéticos estiverem versionados e a CI automatizada passar. A inspeção manual de amostras, a sessão Colab com GPU, a retomada real, a calibração em `val`, a avaliação em `test` e a liberação do pacote são evidências pós-merge. Elas não impedem a conclusão desta entrega de implementação. O responsável registra esses resultados nas tarefas depois de executar o notebook; ajustes identificados podem originar novas specs.

## Dependências

- Dataset YOLO anotado, com manifesto, autorização de uso e grupos suficientes para os três splits.
- Google Colab, Drive privado com espaço para dados e checkpoints e acesso aos pesos base YOLO11.

## Dúvidas pendentes

Nenhuma para a especificação. Os valores dos gates, da confiança e das tolerâncias de paridade serão definidos na tarefa de calibração com `val`.
