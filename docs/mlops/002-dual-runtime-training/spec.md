# MLOPS-002 — Treinamento reproduzível Colab e GPU local

- **ID:** MLOPS-002
- **Status:** rascunho
- **Responsável:** MLOps
- **Última atualização:** 2026-11-30
- **Relacionadas:** [MLOPS-001 — Fine-tuning YOLO11m](../001-yolo11-omr/spec.md)

## Objetivo

Oferecer uma única pipeline versionada com entradas para Google Colab e Docker local, retomada após interrupção e artefatos que permitam identificar e transferir cada execução.

## Problema

Os notebooks existentes executam etapas alternativas no mesmo artefato, escrevem em `/content/` e não persistem checkpoints dos dois estágios após cada época. Se o runtime do Colab for encerrado, o progresso local pode desaparecer; hoje os caminhos Colab e máquina local também não compartilham uma fonte de código executável.

O Colab impõe limites variáveis de sessão e recursos. Esta spec reduz o trabalho perdido com retomada persistida e oferece treino local, sem pressupor que a causa das desconexões tenha sido diagnosticada.

## Escopo

- Núcleo Python compartilhado com entradas notebook Colab e CLI em Docker GPU/CPU.
- YOLO11m e YOLO26m, configuração explícita e fluxo padrão de dois estágios.
- Alternativas explícitas para o detector original de cinco classes, busca opcional e receita curta do estágio 2.
- Checkpoints por época, retomada e transferência manual entre ambientes.
- Validação e preparação determinística dos dados, relatórios por classe e metadados reproduzíveis.

## Fora de escopo

- Treino/avaliação real do dataset nesta spec antes de haver acesso operacional ao Docker com GPU e ao runtime Colab.
- Correção oficial de provas, associação de marcações com questões, OCR, exportação de inferência e integração com backend.
- Publicação automática de pesos ou alterações no contrato HTTP.

## Requisitos

- **REQ-001:** a entrada Colab e a CLI local devem carregar a mesma revisão explícita do código versionado. A configuração YAML deve distinguir parâmetros científicos de caminhos e dispositivo e selecionar modelo, fluxo, receita, dataset, execução, seed e parâmetros. A CLI deve fornecer `validate`, `prepare`, `train`, `resume` e `evaluate`; também deve oferecer importação e exportação de pacotes para transferência.
- **REQ-002:** `two_stage/optimized` deve ser o fluxo padrão, com `stage1` para localizar questões e `stage2` para opções/respostas. A entrada deve selecionar somente o fluxo pedido. Busca e receitas alternativas não podem ser disparadas por executar todas as células do notebook. Os checkpoints usados por avaliação devem ser apontados explicitamente.
- **REQ-003:** Compose separado da aplicação deve expor serviços GPU e CPU. O serviço local monta dados somente leitura e grava execuções em diretório persistente configurável; logs, interrupção e retomada devem funcionar após fechar o terminal enquanto Docker e o computador permanecerem ativos.
- **REQ-004:** o perfil inicial para RTX 3060 de 12 GB deve usar resoluções 1024 (stage1) e 1280 (stage2), batch 2, AMP, cache desligado e dois workers. Falta de memória deve preservar o checkpoint e orientar nova execução identificada se batch ou resolução forem alterados. CPU deve permanecer disponível para validação e inferência.
- **REQ-005:** `last.pt` deve ser salvo a cada época. No Colab, cada checkpoint deve ser publicado no Google Drive em geração independente, acompanhado de checksum, configuração e progresso; publicar o ponteiro para a geração somente depois de verificar todos os arquivos. Uma falha deve interromper o treino e preservar a última geração válida. Retomada deve carregar o estado salvo de época e otimizador. Pacotes manuais devem verificar modelo, fluxo, seed, parâmetros, hash do dataset e integridade antes de importar, permitindo remapear caminhos e dispositivo. Tentativa interrompida de busca pode reiniciar e essa limitação deve ser registrada.
- **REQ-006:** cada execução deve registrar revisão do código, configuração resolvida, inventário completo de versões instaladas, versões de Python/PyTorch/TorchVision/Ultralytics/CUDA, hardware, seed, argumentos efetivos, hashes do dataset e pesos iniciais, splits, checkpoints e retomadas. O manifesto registra `version`, `source`, `license` e `annotation_criteria` do `data.yaml` quando informados, usando `null` quando ausentes; esses valores compõem o hash do dataset. Ambiente candidato comum: Python 3.11 ou 3.12, PyTorch 2.9.1, TorchVision 0.24.1, Ultralytics 8.4.215, Pillow 12.1.0 e PyYAML 6.0.3. A adoção operacional depende de preflight GPU em ambos ambientes; não é garantida igualdade numérica entre placas diferentes. Python exato e hardware são registrados, mas a retomada admite 3.11/3.12 se a pilha PyTorch/TorchVision/Ultralytics, revisão e hash do código coincidirem.
- **REQ-007:** aceitar anotações negativas vazias; rejeitar imagem ilegível, classe/coordenada inválida, pares imagem/rótulo inconsistentes e duplicata binária entre splits. Preservar os splits. Recortes devem calcular a interseção da caixa da opção/resposta com o recorte da questão, sem rótulos que excedam o recorte; publicação de dados preparados deve ser atômica e recusar uma preparação preexistente para não misturar arquivos antigos. Seleção de checkpoints usa métricas de validação; teste é avaliado somente em comando explícito.

## Contratos e interfaces

- CLI: `python -m gabaritai_ml {validate,prepare,train,resume,evaluate,export,import} --config <arquivo.yaml>`. Flags `--dataset`, `--output` e `--device` mudam apenas caminhos ou dispositivo. Retomada e avaliação exigem estágio explícito; avaliação exige `--split val|test`.
- Configuração: `run_id`, `model` (`yolo11m.pt|yolo26m.pt`), `workflow` (`two_stage|five_class`), `recipe`, `dataset`, `output`, `seed`, blocos `runtime` e `training`.
- Execução persistida: `configuration.json`, `run.json`, `dataset-manifest.json`, `environment.json`, pesos `best.pt`/`last.pt`, `args.yaml`, `results.csv`, progresso, métricas JSON, curvas e relatórios visuais. Artefatos ficam fora do Git.
- Bundle: ZIP com versão de formato, run/stage, modelo, fingerprint da configuração, SHA-256 do dataset e SHA-256 de cada arquivo incluído. O import só escreve em um estágio ausente.
- Perfil GPU: container CUDA 12.8/PyTorch 2.9.1 com uma GPU NVIDIA reservada. Preflight requer CUDA visível, versões fixadas e dataset válido.

## Critérios de aceite

- **AC-001:** a mesma revisão, receita e dataset produzem o mesmo hash dos arquivos preparados e o mesmo fingerprint científico em Colab e local; somente caminhos e dispositivo podem variar durante retomada.
- **AC-002:** cada modelo completa um treino sintético curto dos dois estágios na RTX 3060, registrando tempo médio por época e memória de pico.
- **AC-003:** um treino local iniciado em container destacado continua após fechar navegador/terminal e grava progresso consultável por logs do container.
- **AC-004:** depois de salvar uma época no Colab, interromper o runtime e retomá-lo permite continuar `last.pt` com otimizador/época sem reiniciar o estágio.
- **AC-005:** bundle produzido em Colab pode ser importado e retomado localmente e vice-versa, mantendo estado e registrando mudança de hardware.
- **AC-006:** configuração, modelo ou dataset incompatível, bundle truncado e checkpoint corrompido são rejeitados sem substituir a geração válida anterior.
- **AC-007:** testes determinísticos cobrem validação, recortes e remapeamento, configuração/fingerprint, persistência, checksums e transferência; CI roda os testes sintéticos e valida JSON/sintaxe dos notebooks.
- **AC-008:** treino completo do fluxo padrão registra conclusão ou early stopping, checkpoint selecionado por validação, métricas por classe e artefatos recuperáveis. Treino curto não comprova qualidade estatística.

## Dependências

- Docker Desktop com engine Linux e backend WSL2, NVIDIA GPU passthrough e driver compatível com CUDA 12.8. Docker Desktop 4.90, engine e passthrough foram confirmados nesta revisão.
- Google Colab, acesso ao Google Drive e capacidade de ler o repositório no SHA definido no notebook.
- Dataset YOLO privado com `train`, `valid`, `test`, `data.yaml` e cinco classes na ordem documentada em MLOPS-001; não foi encontrado nesta sessão.
- Python 3.11.14/PyTorch 2.9.1+cu128/TorchVision 0.24.1+cu128/Ultralytics 8.4.215/CUDA 12.8 passaram preflight local na GPU. Preflight do Colab e persistência Drive seguem pendentes.

## Dúvidas pendentes

- Smokes sintéticos confirmaram batch 2/AMP em 1024 e 1280 para os dois modelos. Durações/picos alocados: YOLO11m 11,82 s/2,64 GB (stage1), 9,50 s/4,42 GB (stage2); YOLO26m 13,45 s/2,99 GB (stage1), 10,50 s/5,06 GB (stage2). Cada medição veio de uma época com apenas duas imagens por split e não prevê desempenho ou qualidade no dataset real.
- Persistência síncrona do checkpoint em Google Drive após toda época pode limitar velocidade; medir a cópia e o tempo de época em runtime real.
- O dataset real não estava disponível em `mlops/`; tamanho, licença/origem e isolamento por prova não foram validados.
