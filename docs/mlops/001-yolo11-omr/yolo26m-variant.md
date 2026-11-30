# Variante YOLO26m

Data: 2026-11-19. Entrada: `mlops/notebooks/yolo26m_omr_pipeline.ipynb`.

## Escopo

Derivar um notebook autossuficiente do canônico YOLO11m, preservando a origem. Substituir todas as inicializações e o modelo registrado por `yolo26m.pt`; atualizar instalação para `ultralytics==8.4.215`, versão estável mais recente consultada no [PyPI](https://pypi.org/project/ultralytics/). A [documentação YOLO26](https://docs.ultralytics.com/models/yolo26/) apresenta YOLO27 como ainda não lançado. Não instalar pacotes ou executar treino no host.

Preservar classes, splits, busca, receitas AdamW e os fluxos de cinco classes e de dois estágios. Isolar resultados/datasets derivados com nomes YOLO26m e remover todas as saídas e contagens de execução herdadas. Corrigir apenas os textos de entrada/saída que mencionavam Drive apesar dos caminhos `/content/`.

Não retomar pesos YOLO11m; treinar a partir de pesos pré-treinados YOLO26m. As limitações existentes de recortes, inferência e seleção de checkpoints descritas na spec permanecem; esta entrega não implementa correção oficial de provas nem certifica qualidade do modelo. O teste continua reservado à avaliação final, sem seleção de hiperparâmetros por seus resultados.

## Tarefas e verificações

- [x] Criar variante com nome distinto e manter bytes do notebook original.
- [x] Atualizar modelo, dependência e destinos; limpar saídas e documentar uso.
- [x] Conferir JSON, sintaxe das células Python, ausência de referências ao modelo antigo no código e preservação dos demais parâmetros.
- [ ] Confirmar instalação/imports em sessão limpa do Colab, carregamento YOLO26m, treino curto, validação e inferência CPU.
- [ ] Executar treino completo e avaliar qualidade/latência dos dois estágios.

A verificação local é estática, sem executar células, instalar dependências ou consumir GPU. As células de suporte não receberam nova lógica determinística nesta variante; não houve ciclo TDD de execução nesta entrega.
