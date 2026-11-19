# MLOPS-001 — Notebook autossuficiente YOLO11m

Status: implementação; execução real pendente.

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
