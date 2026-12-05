# MLOps

## MLOPS-002 — Colab e GPU local

[`notebooks/mlops002_dual_runtime.ipynb`](notebooks/mlops002_dual_runtime.ipynb) carrega o código pelo SHA completo informado em `REPO_REF`. As entradas Colab e local usam os mesmos módulos de [`pipeline/`](pipeline/), presets YAML e revisão de dependências. O notebook inicia em `ACTION='validate'`; escolha a ação antes de executar. O fluxo padrão `two_stage/optimized` não inicia a busca nem outras receitas.

### Pré-requisitos locais

- Docker Desktop com engine Linux, backend WSL2 e Compose v2.
- Driver NVIDIA compatível com CUDA 12.8 e GPU visível para Docker Desktop. O preflight do container confirmou RTX 3060 com 12 GB e PyTorch 2.9.1+cu128; batch 2 durante treino real ainda precisa ser medido.
- Pasta do dataset YOLO já extraída fora do repositório. A montagem do Compose é somente leitura.
- Diretório persistente de execuções fora da pasta sincronizada do OneDrive.
- Em `data.yaml`, informe `metadata.version`, `metadata.source`, `metadata.license` e `metadata.annotation_criteria`; os valores são versionados junto do hash do dataset.

Os comandos a seguir são executados na raiz do repositório em PowerShell:

```powershell
$env:MLOPS_DATA_DIR = 'D:\datasets\dataset_v0'
$env:MLOPS_RUNS_DIR = 'C:\gabaritai-mlops\runs'
$env:MLOPS_CODE_REVISION = (git rev-parse HEAD).Trim()
docker compose -f mlops/compose.yaml --profile gpu build train-gpu
docker compose -f mlops/compose.yaml --profile gpu run --rm train-gpu validate --config /opt/gabaritai/pipeline/configs/yolo11m-two-stage.yaml --device 0
docker compose -f mlops/compose.yaml --profile gpu run --rm train-gpu prepare --config /opt/gabaritai/pipeline/configs/yolo11m-two-stage.yaml
```

Para treinar em segundo plano e consultar logs depois de fechar o terminal:

```powershell
docker compose -f mlops/compose.yaml --profile gpu run -d --name gabaritai-mlops-yolo11m train-gpu train --config /opt/gabaritai/pipeline/configs/yolo11m-two-stage.yaml --stage all --device 0
docker logs -f gabaritai-mlops-yolo11m
docker stop gabaritai-mlops-yolo11m
```

O container continua pelo daemon Docker enquanto o computador e o Docker Desktop permanecerem ligados. Cada época atualiza `last.pt` no diretório montado em `MLOPS_RUNS_DIR`. Retome o estágio interrompido com `docker compose -f mlops/compose.yaml --profile gpu run -d --name gabaritai-mlops-yolo11m-resume train-gpu resume --config /opt/gabaritai/pipeline/configs/yolo11m-two-stage.yaml --stage stage1 --device 0`; use `stage2` se a interrupção ocorreu no segundo estágio. Acompanhe com `docker logs -f gabaritai-mlops-yolo11m-resume`. Se a configuração de batch ou resolução mudar, atribua outro `run_id` no YAML.

Para avaliar uma etapa, use `evaluate --config ... --stage stage1 --split val`. O teste só é lido quando `--split test` for passado explicitamente. Para uma verificação pequena de inferência CPU, passe também `--device cpu --cpu-smoke`; essa opção executa a avaliação do split escolhido e uma inferência na primeira imagem.

O perfil CPU usa a mesma imagem e a mesma CLI, sem reservar GPU:

```powershell
docker compose -f mlops/compose.yaml --profile cpu run --rm train-cpu validate --config /opt/gabaritai/pipeline/configs/yolo11m-two-stage.yaml --device cpu
```

### Colab e recuperação

1. Faça commit e push da pipeline, copie o SHA completo do commit e informe-o em `REPO_REF` no notebook. O runtime instala `requirements-runtime.txt`, faz checkout detached desse SHA e registra o ambiente.
2. Coloque `dataset_v0.zip` em `MyDrive/GabaritAI/mlops/`. O notebook copia e extrai os dados para `/content/dataset_v0`; dados de treino não são enviados ao Git.
3. Selecione o preset `yolo11m-two-stage.yaml` ou `yolo26m-two-stage.yaml`, defina um `RUN_ID` exclusivo e escolha `ACTION='prepare'` seguido de `ACTION='train'`. O padrão é apenas validação.
4. Checkpoints completos, progresso e hashes são gravados no Drive ao final de cada época. Após perder o runtime, abra um novo runtime com o mesmo SHA, dataset, preset e `RUN_ID`, selecione `ACTION='resume'` e um estágio (`stage1` ou `stage2`). A CLI recria os dados locais temporários quando necessário e verifica o fingerprint antes de restaurar a última geração íntegra.
5. Para mover o estágio entre Colab e local, execute `ACTION='export'` com `STAGE` explícito e leve o ZIP junto do dataset; no ambiente de destino, execute `prepare` e então `import` com o mesmo preset, `RUN_ID` e estágio. O import verifica modelo, receita, seed, hash de dados e arquivos antes de escrever.

Os presets incluem YOLO11m e YOLO26m no fluxo otimizado, uma receita curta para comparação inicial e busca opcional de cinco classes. A busca pode ser iniciada apenas com o preset `five-class-search`; ela não retoma uma tentativa interrompida. Cada tentativa concluída salva seus CSVs e YAMLs no Drive; uma busca reiniciada conserva esses registros em `search-history`. Parâmetros de partida para RTX 3060: batch 2, AMP, cache desligado, dois workers, resolução 1024/1280.

O ambiente fixa PyTorch 2.9.1, TorchVision 0.24.1, Ultralytics 8.4.215, Pillow 12.1.0 e PyYAML 6.0.3, com Python 3.11 ou 3.12. Cada execução registra o inventário completo dos pacotes instalados, além de CUDA, GPU e memória. A CLI rejeita mudanças nas versões da pilha de treino e revisão do código durante uma retomada; mudanças de Python suportadas e de hardware ficam registradas no histórico. Esses candidatos precisam passar pelo preflight real no Colab; a spec permanece em rascunho até essa validação.

### Testes sintéticos

O workflow `MLOps notebook structure` roda `pytest mlops/pipeline/tests` com imagens pequenas e valida os arquivos JSON e a sintaxe dos notebooks. Para rodar os testes localmente, sem instalar Python no Windows, eles podem ser executados no runtime Colab depois do checkout da revisão.

## Histórico MLOPS-001

Os notebooks abaixo foram preservados. A lógica e as saídas permanecem autossuficientes e executadas no Colab conforme a spec MLOPS-001.

## Variante YOLO26m

[`notebooks/yolo26m_omr_pipeline.ipynb`](notebooks/yolo26m_omr_pipeline.ipynb) é a variante separada solicitada, derivada do notebook atual. Usa `yolo26m.pt` em todos os treinos e `ultralytics==8.4.215`, versão estável mais recente consultada no [PyPI](https://pypi.org/project/ultralytics/) em 2026-11-19. YOLO26 é a família lançada atual; a [documentação oficial](https://docs.ultralytics.com/models/yolo26/) ainda apresenta YOLO27 como não lançado.

Preserva os fluxos original e de dois estágios, classes e receitas; remove as saídas antigas. Os datasets derivados e resultados dos estágios recebem caminhos exclusivos `dataset_yolo26m_stage1/2` e `runs_yolo26m_stage1/2` em `/content/`. O fluxo original usa `RUN_ID='yolo26m-001'`. Abra no Colab em sessão limpa, envie `dataset_v0.zip` e escolha o fluxo antes de executar. As limitações de recortes, seleção de checkpoints e avaliação integrada da origem permanecem documentadas. Validação local apenas de estrutura/sintaxe; execução Colab pendente. Este arquivo também usa Git LFS.

## Fonte da verdade

O notebook canônico é [`notebooks/yolo11_omr_pipeline.ipynb`](notebooks/yolo11_omr_pipeline.ipynb), atualizado com a cópia integral de `yolo11_omr_pipeline-2.ipynb` fornecida em 2026-11-19. Código, markdown e saídas foram preservados sem alterações. SHA-256: `2b0c894495785c9021e843731bf05b558ae18293f0ef0c634f62b75442f2bdb6`.

Esta versão contém o fluxo original de cinco classes e, depois, um fluxo de dois estágios: localização de `question` na página e detecção de `option`/`response` nos recortes. O segundo estágio tem treino inicial e treino otimizado alternativos. Escolha o fluxo e as células antes de executar; executar tudo também dispara a busca e os treinos do fluxo original. As instruções de caminhos no markdown do notebook ainda mencionam Drive, mas o código usa `/content/`.

O arquivo registra uma execução parcial do segundo estágio otimizado em T4, interrompida na saída da época 50/200. Isso não comprova conclusão nem qualidade do pipeline integrado. A [avaliação de migração para YOLO26s](../docs/mlops/001-yolo11-omr/yolo26s-assessment.md) descreve esforço e pendências; a arquitetura oficial continua YOLO11m.

## Fluxo original de cinco classes

Abra `mlops/notebooks/yolo11_omr_pipeline.ipynb` no Google Colab. Não é necessário clonar o repositório. Envie manualmente `dataset_v0.zip` para `/content/` no Colab. O notebook extrai o ZIP e espera a pasta `/content/dataset_v0`. Ajuste `RUN_ID` e execute as células em ordem. GPU é recomendada; CPU é suportada com batch pequeno, sem promessa de duração prática.

O notebook usa cinco classes e preserva train/valid/test. Busca 10 configurações por até 50 épocas e treina a melhor configuração por até 150 épocas. O teste é reservado para avaliação final. Arquivos vazios são negativos válidos.

Os resultados ficam em `/content/runs/RUN_ID`: pesos em final/weights, hiperparâmetros em search, configuração, ambiente e métricas. Ative RESUME_SEARCH para recuperar o histórico concluído e RESUME_FINAL para retomar last.pt. Não altere dados nem configuração durante retomada. Uma tentativa interrompida da busca pode ser refeita.

Baixe os artefatos antes de encerrar o runtime do Colab; mantenha pesos e dados fora do Git. Não há ONNX, OCR ou integração com correção de provas. A verificação operacional de busca e retomada no Colab está pendente. Não há comprovação de isolamento por prova de origem sem manifesto.

O notebook oficial inclui saídas do Colab e é armazenado integralmente com Git LFS. Em um clone, use `git lfs pull` para obter o arquivo.

## Fluxo de dois estágios

Depois do fluxo original, as células preparam `/content/dataset_stage1` (uma classe: `question`) e `/content/dataset_stage2` (duas classes: `option`, `response`), preservando train/valid/test. O estágio 1 treina YOLO11m em 1024 por até 150 épocas; o estágio 2 oferece 50 épocas em 640 ou treino otimizado de até 200 épocas em 1280. Os resultados ficam em `/content/runs_stage1` e `/content/runs_stage2`, fora de `RUN_ID`.

A última célula visualiza métricas existentes e executa uma demonstração em um JPG aleatório do teste. A escolha de pesos usa ordenação textual de diretórios; confira os checkpoints antes de interpretar a saída. A demonstração não mede acerto de correção de provas, nem substitui avaliação quantitativa integrada. Consulte os limites e a validação pendente na spec.
