# Treinamento RF-DETR Medium para GabaritAI

Pipeline local para fine-tuning do RF-DETR Medium na GPU NVIDIA. A receita segue os valores fornecidos para a versão v4 do dataset, com entrada 576 × 576 e até 100 épocas. O comando padrão do Docker inicia o treinamento. Ele não foi iniciado durante a configuração deste projeto.

## Requisitos

- Docker Desktop com suporte a GPU NVIDIA e driver compatível com CUDA 12.6.
- Dataset exportado em COCO na pasta `base-v4-roboflow`, com `train`, `valid` e `test`.
- A versão v4 exportada deve conter o pré-processamento Auto-Orient registrado na receita.
- Na primeira execução, o Docker baixa dependências e o checkpoint pré-treinado Medium. Esse download ocorre antes do treinamento.

O dataset é montado como somente leitura. Pesos, métricas e gráficos ficam no diretório `mlops/runs/` do host.

Se o dataset estiver em outra pasta, defina a variável no PowerShell antes de executar:

```powershell
$env:GABARITAI_DATASET_DIR = 'D:\dados\base-v4-roboflow'
```

## Receita configurada

| Item | Valor |
|---|---:|
| Arquitetura | RF-DETR Medium pré-treinado |
| Resolução | 576 × 576, Stretch |
| Épocas máximas | 100 |
| Early stopping | Paciência 15, melhoria mínima 0,0005 |
| Learning rate | 0,0001 |
| Learning rate do encoder | 0,00015 |
| Loss classe / caixa / GIoU | 1 / 5 / 2 |
| Matcher classe / caixa / GIoU | 2 / 5 / 2 |
| Queries | 300 |
| Otimizador | AdamW, weight decay 0,0001 |
| Batch | Físico 2, efetivo 8 com acumulação 4 |
| Precisão e EMA | BF16 e EMA ativados |
| DataLoader | 4 workers |
| Seed | 42 |

Brilho ±15%, exposição ±10%, saturação ±25% e ganho de câmera 0,05 usam probabilidade independente de 13% cada, somente no treino. Desfoque, ruído extra, recorte, mosaico, escala de cinza, flip, rotação, perspectiva e MixUp ficam desativados. A exposição local é representada por `RandomGamma` e o ganho da câmera por `GaussNoise` com escala configurada em 0,05. Os valores e probabilidades seguem a receita, enquanto as funções matemáticas e o gerador aleatório não são idênticos ao serviço hospedado.

O RF-DETR transforma a entrada para o quadrado 576 × 576 sem letterbox. As caixas COCO são adaptadas pelo pipeline de dados do modelo. A validação roda a cada época. O teste é usado somente após selecionar o melhor checkpoint pela validação.

O batch começa em 2. Se ocorrer falta de VRAM, o script retoma o último checkpoint completo com batch 1 e acumulação 8. O modo definitivo não tem limite de tempo e não troca a arquitetura Medium nem reduz a resolução. Em uma RTX 3060 de 12 GB, o uso de memória e a duração por época são registrados para que você acompanhe a execução.

## Executar

Abra o PowerShell na pasta `mlops`:

```powershell
cd "C:\Users\lucas\OneDrive\Área de Trabalho\GabaritAI 20\mlops"
```

Construa a imagem:

```powershell
docker compose build
```

Confira a base, o suporte ao RF-DETR Medium e a GPU sem iniciar épocas:

```powershell
docker compose run --rm train python train.py --mode check
```

Inicie o treinamento em segundo plano:

```powershell
docker compose up -d
```

Acompanhe o log em outra janela do PowerShell:

```powershell
docker compose logs -f train
```

O gráfico ao vivo fica em `runs/<id>/plots/04_validation_map_live.png`. Para acompanhar a GPU em outra janela:

```powershell
nvidia-smi -l 2
```

O processo de logs pode ser fechado com `Ctrl+C`. Isso encerra apenas o acompanhamento, e mantém o container treinando em segundo plano.

## Parar e retomar

Para pedir que o container pare:

```powershell
docker compose stop -t 120 train
```

Retome explicitamente a pasta da execução interrompida:

```powershell
docker compose run --rm train python train.py --mode resume --run-dir /workspace/runs/ID_DA_EXECUCAO --epochs 100
```

O resume exige que a pasta contenha uma execução Medium interrompida e um checkpoint completo. Uma execução concluída deve ser avaliada com `--mode evaluate` ou uma nova rodada deve começar com `--mode train`.

## Outras operações

Treino curto de diagnóstico, sem gerar uma execução de produção:

```powershell
docker compose run --rm train python train.py --mode smoke --epochs 1
```

Avaliar a execução mais recente após o treinamento:

```powershell
docker compose run --rm train python train.py --mode evaluate
```

Indicar explicitamente uma execução:

```powershell
docker compose run --rm train python train.py --mode evaluate --run-dir /workspace/runs/ID_DA_EXECUCAO
```

## Saídas

Cada execução cria uma pasta independente em `runs/<id>/`, com configuração efetiva, auditoria do dataset, histórico CSV, métricas por classe, avaliação COCO, previsões, inspeção de erros e gráficos em português com identidade GabaritAI. Os títulos e séries dos novos gráficos não usam o nome da plataforma de referência.

Os pesos finais ficam em:

- `best/model.pth` para checkpoint RF-DETR.
- `best/weights.pt` com o mesmo conteúdo, carregado e verificado por `RFDETRMedium(pretrain_weights=...)`, seguindo a mesma forma de fornecer pesos usada pelo backend.
- `trials/trial_01_gabaritai_medium_576/last.ckpt` para retomada com estado de treino.

O peso atual da aplicação não é substituído. O backend atual instancia Small a 704 px, enquanto esta rodada treina Medium a 576 px. A integração do novo modelo à aplicação exige uma alteração separada no backend e deve respeitar o mapeamento de classes.
