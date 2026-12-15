# Treinamento local RF-DETR

Pipeline local para fine-tuning do RF-DETR Small na RTX 3060, usando o dataset COCO em `base-v4-roboflow`.

## Requisitos

- Docker Desktop atualizado com backend Linux e suporte a GPU NVIDIA.
- Driver NVIDIA compatível com CUDA 12.6.
- Base em `C:\Users\lucas\OneDrive\Área de Trabalho\base-v4-roboflow`, com `train`, `valid` e `test`.
- A primeira construção baixa as dependências e os pesos pré-treinados. Esse download inicial fica fora do orçamento de treino.

O Compose monta a base como somente leitura e mantém pesos baixados em um volume Docker. Os resultados ficam em `mlops/runs/`.

Se a base estiver em outra pasta, defina `GABARITAI_DATASET_DIR` no PowerShell antes de executar.

```powershell
$env:GABARITAI_DATASET_DIR = 'D:\dados\base-v4-roboflow'
```

## Execução

Na pasta `mlops`, valide dataset e GPU, faça um treino curto de diagnóstico ou rode a validação inicial de 10 épocas. `docker compose up --build` também inicia essa validação.

```powershell
docker compose run --rm train python train.py --mode check
docker compose run --rm train python train.py --mode smoke
docker compose up --build
```

Esta primeira rodada usa uma única configuração alinhada aos valores visíveis na Roboflow e não calcula métricas no conjunto de teste. Ela treina por até 10 épocas; a paciência de early stopping fica em 15 épocas e a melhoria mínima em 0,0005, portanto a rodada inicial termina pelo limite de 10 se não houver outro encerramento. O comando pode ser executado diretamente após a imagem ter sido construída.

```powershell
docker compose run --rm train python train.py --mode validate --epochs 10
```

Depois de revisar os resultados, continue o mesmo treinamento a partir do último checkpoint, ampliando o limite de épocas. Por exemplo:

```powershell
docker compose run --rm train python train.py --mode resume --run-dir /workspace/runs/ID_DA_EXECUCAO --epochs 40
```

O comando de busca com vários candidatos continua disponível, se desejado.

```powershell
docker compose run --rm train python train.py --mode search
```

Se o processo for interrompido, retome a execução mais recente a partir do último checkpoint de época.

```powershell
docker compose run --rm train python train.py --mode resume
```

Para avaliar o modelo da execução mais recente ou indicar uma pasta específica:

```powershell
docker compose run --rm train python train.py --mode evaluate
docker compose run --rm train python train.py --mode evaluate --run-dir /workspace/runs/20261215-143000
```

Na validação inicial, os hiperparâmetros mostrados na captura são: LR `0,0001`, LR do encoder `0,00015`, early stopping com paciência 15 e delta `0,0005`, pesos de loss classe/caixa/GIoU `1/5/2`, custos do matcher `2/5/2` e 300 queries. As augmentations são brilho ±15%, exposição ±10%, saturação ±25% e ganho/ruído de câmera σ=0,05, cada uma com probabilidade de 13%; blur, ruído extra, recorte, mosaic e escala de cinza ficam desativados. A versão local representa exposição com `RandomGamma` 90–110 e saturação com `ColorJitter` 0,75–1,25; valores e probabilidades seguem a captura, enquanto a transformação matemática de exposição depende da biblioteca local. As configurações ficam registradas em `effective_config.json`.

O comando `search` limita cada candidato a seis épocas para comparação e continua o melhor candidato até o limite informado por `--epochs` (padrão 10). `--mode resume` retoma o último checkpoint completo. O orçamento é aproximado e o tempo de cada época depende da GPU, resolução, memória livre e validação.

## Saídas

Cada execução cria uma pasta com a auditoria da base, resumo de hardware, configuração e histórico dos experimentos. `best/model.pth` guarda o melhor checkpoint RF-DETR, recarregável por `RFDETR.from_checkpoint(...)`. O limiar de confiança é escolhido na validação e então congelado para a avaliação final do teste.

Os gráficos PNG, amostras de anotações, previsões de validação/teste, casos com erros, métricas JSON/CSV e pesos aparecem em `runs/<id>/`. A avaliação final usa `pycocotools.COCOeval` com `maxDets=500` para mAP@50:95, mAP@50, mAP@75, AP por classe, AP small/medium/large e recall. Métricas customizadas, limiar de confiança, matriz de confusão e erros servem à análise do produto. Os grupos `IMG` e demais arquivos recebem resultados separados. Veja `validation_metrics.json`, `test_metrics.json`, `metrics_history.csv` e `best/metrics.json`.

Os gráficos incluem distribuição e tamanho dos objetos, losses, mAP por época e classe, precisão-recall, F1 por limiar, matrizes de confusão, learning rate, VRAM/tempo por época, comparação de trials, erros e AP por tamanho (`plots/15_coco_ap_by_size.png`).

## Notas do dataset

- O script copia os JSONs COCO para a pasta da execução, elimina a categoria raiz `Provas-14-12` sem objetos e remapeia as quatro classes reais para IDs de 0 a 3.
- As imagens são referenciadas por caminho absoluto dentro do container. A origem permanece montada somente para leitura.
- O prefixo `IMG` é usado apenas como aproximação para agrupar fotografias de celular nos relatórios.
- A avaliação final usa COCOeval oficial. O mAP customizado fica restrito aos diagnósticos de correspondência e erros específicos do produto.
- A busca começa com Small, resolução 704, batch 2 e acumulação 4, usando precisão BF16 e gradient checkpointing. Em falta de VRAM, retenta batch 1 com acumulação 8. O experimento de resolução 800 só é executado se o orçamento permitir.
- As augmentations customizadas usam Albumentations 2.0.8, com valores e probabilidades alinhados aos controles visíveis na captura da Roboflow. A conversão para Albumentations implementa a mesma intenção de cada transformação; o gerador aleatório da execução local não é idêntico ao serviço hospedado.
