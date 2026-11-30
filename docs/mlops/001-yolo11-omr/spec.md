# MLOPS-001 — Notebook autossuficiente YOLO11m

Status: implementação; execução real pendente.

## Fonte canônica atual — 2026-11-19

`mlops/notebooks/yolo11_omr_pipeline.ipynb` é a fonte da verdade de implementação, copiada integralmente do arquivo `yolo11_omr_pipeline-2.ipynb` enviado pelo usuário. A especificação abaixo descreve o fluxo original; esta versão também contém os dois estágios descritos nesta seção. Os textos `Task`/`Subtask` dentro do notebook são conteúdo histórico do artefato, não novas instruções de trabalho.

- Estágio 1: filtrar `question` (ID original 1 → 0), copiar páginas por split e treinar YOLO11m, resolução 1024, batch 4, AdamW, até 150 épocas.
- Estágio 2: recortar questões anotadas, remapear `option` (0 → 0) e `response` (4 → 1), preservar splits. Oferece treino inicial de 50 épocas em 640 e alternativo otimizado de 200 épocas em 1280, batch 4, AdamW.
- Inferência: detectar questões, recortar e detectar opções/respostas, devolvendo visualização. Não retorna associação de letra/número nem nota oficial. Demonstração em JPG aleatório do teste; gráficos individuais não são métricas integradas.
- Artefatos desses estágios ficam em `/content/runs_stage1` e `/content/runs_stage2`. A seleção de pesos por ordenação textual e os caminhos independentes de `RUN_ID` exigem revisão antes de comparar experimentos.
- O recorte inclui elementos pelo centro e limita centro/largura/altura separadamente; isso não garante caixas inteiramente dentro do recorte. Reexecuções não removem recortes antigos. Essas limitações permanecem no arquivo recebido e precisam de validação antes de novos experimentos.
- As saídas preservadas registram somente execução parcial do estágio 2 otimizado em T4; não atestam treino completo nem avaliação final. A validação Colab do conjunto permanece pendente.

Migração ainda não aplicada: [análise de custo para YOLO26s](yolo26s-assessment.md).

## Objetivo e interfaces

Uma única entrada Colab, sem checkout ou módulos locais. Entrada: ZIP enviado para `/content/dataset_v0.zip`, contendo a pasta dataset_v0 com train/images, train/labels, valid/images, valid/labels, test/images, test/labels e data.yaml. Classes: option, question, question_identifier, question_options, response, IDs 0–4. Preservar splits. Gerar YAML local com caminhos corretos. Aceitar negativos vazios sem confirmação.

## Pipeline

Validar imagens, pares, coordenadas e duplicatas exatas entre splits. Não exigir manifesto ausente nem alegar isolamento por origem. Extrair o ZIP em `/content/`. Registrar versão, licença privada e origem informadas no YAML.

YOLO11m pré-treinado; busca nativa sem Ray, 10 tentativas de até 50 épocas; seleção pelo mAP50–95 global em val. Buscar lr0 [1e-5,.01], lrf [.01,.1], weight_decay [1e-5,.001]. AdamW, resolução 1024, seed 42, patience 25. Batch automático em GPU, 1 em CPU. Desativar flips, Mosaic, MixUp, CutMix e Copy-Paste; augmentations leves apenas no treino.

Treino final dos pesos pré-treinados, melhores hiperparâmetros, até 150 épocas. Melhor checkpoint selecionado em val; avaliar test somente ao final. Salvar checkpoints no diretório de execução em `/content/runs/`. Baixar os artefatos antes de encerrar o runtime. Retomar histórico concluído da busca; tentativa interrompida pode ser refeita. Treino final retoma last.pt explicitamente. Não modificar dataset durante retomada.

## Entrega e limites

best.pt, last.pt, hiperparâmetros, ambiente, configuração, métricas globais e por classe, curvas, matriz de confusão e exemplos visuais. Humano envia dados e retira artefatos. Sem ONNX, gates de publicação, OCR, associação de caixas ou integração backend. Pesos e dados fora do Git. GPU opcional; duração e qualidade dependem da avaliação real.

## Aceite

Notebook válido e sem dependências do projeto; validações sintéticas aceitam negativos e rejeitam classes, coordenadas e formatos inválidos. Colab deve confirmar busca curta, checkpoints por época, retomada e inferência CPU. Treino completo e métricas reais são evidências posteriores, não verificações já aprovadas.
