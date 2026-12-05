# MLOps

## Pipeline compartilhada YOLO26m

A pipeline versionada em [`pipeline/`](pipeline/) atende à CLI em Docker local e ao notebook Colab em [`notebooks/mlops002_dual_runtime.ipynb`](notebooks/mlops002_dual_runtime.ipynb). O preset padrão é `yolo26m-two-stage.yaml`, com `two_stage/optimized`. O fluxo valida apenas até o estágio solicitado e não inicia buscas automaticamente.

### Docker local

Configure os diretórios fora da pasta sincronizada do repositório. O dataset é montado somente para leitura e as execuções usam um diretório persistente.

```powershell
$env:MLOPS_DATA_DIR = 'D:\datasets\dataset_v0'
$env:MLOPS_RUNS_DIR = 'C:\gabaritai-mlops\runs'
$env:MLOPS_CODE_REVISION = (git rev-parse HEAD).Trim()
docker compose -f mlops/compose.yaml --profile gpu build train-gpu
docker compose -f mlops/compose.yaml --profile gpu run --rm train-gpu validate --config /opt/gabaritai/pipeline/configs/yolo26m-two-stage.yaml --device 0
docker compose -f mlops/compose.yaml --profile gpu run --rm train-gpu prepare --config /opt/gabaritai/pipeline/configs/yolo26m-two-stage.yaml
docker compose -f mlops/compose.yaml --profile gpu run -d --name gabaritai-mlops-yolo26m train-gpu train --config /opt/gabaritai/pipeline/configs/yolo26m-two-stage.yaml --stage all --device 0
docker logs -f gabaritai-mlops-yolo26m
```

Retome com `resume --config /opt/gabaritai/pipeline/configs/yolo26m-two-stage.yaml --stage stage1|stage2 --device 0`. Use perfil `cpu` com `--device cpu` para validação e inferência quando não houver GPU. Avalie com `evaluate --config ... --stage stage1|stage2 --split val`; use `--split test` explicitamente somente na avaliação final.

O preset `yolo26m-five-class-search.yaml` inicia uma busca de dez tentativas para as cinco classes. A busca salva o histórico no diretório de execução, mas uma tentativa interrompida não retoma. O preset otimizado de dois estágios usa resolução 1024/1280, batch 2, AMP, cache desativado e dois workers como configuração inicial para RTX 3060.

### Colab

1. Faça push da revisão da pipeline e copie o SHA completo para `REPO_REF` no notebook compartilhado.
2. Coloque `dataset_v0.zip` em `MyDrive/GabaritAI/mlops/`.
3. Selecione `yolo26m-two-stage.yaml`, defina `RUN_ID` único e rode `validate`, `prepare` e a ação de treino desejada.
4. Para retomar, use o mesmo SHA, dataset, preset e `RUN_ID`, selecione `resume` e informe o estágio. Os checkpoints são salvos no Drive após cada época.
5. Use `export` e `import` para transferir um estágio entre Colab e Docker local.

A versão de treino é Ultralytics `8.4.215`, PyTorch `2.9.1`, TorchVision `0.24.1`, Pillow `12.1.0` e PyYAML `6.0.3`. O preflight e os smoke tests locais foram executados em GPU; teste completo com dataset real e persistência Colab/Drive ainda pendentes.

## Notebook autossuficiente YOLO26m

[`notebooks/yolo26m_omr_pipeline.ipynb`](notebooks/yolo26m_omr_pipeline.ipynb) executa no Colab sem clonar o repositório. Envie `dataset_v0.zip` ao runtime e rode as células em ordem. Ele mantém os fluxos de cinco classes e de dois estágios e usa `yolo26m.pt` em todos os treinos. Os resultados ficam em `/content/`. Treino e avaliação reais no Colab permanecem pendentes.

## Verificações

O CI executa `pytest mlops/pipeline/tests`, valida o JSON e a sintaxe Python de todos os notebooks. Execute os testes em container usando as dependências de `pipeline/requirements-test.txt`.
