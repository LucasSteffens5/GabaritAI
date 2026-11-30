# Custo de migração de YOLO11m para YOLO26s

Data: 2026-11-19. Escopo: análise estática do notebook canônico recebido; migração e experimentos não executados.

## Parecer

O custo de adaptação do código é baixo; o custo de demonstrar qualidade é moderado. Estimativa de engenharia: **2–4 horas para uma versão experimental** e **1–2 dias úteis no total para uma comparação revisável**, além do tempo de GPU. São estimativas de planejamento, condicionadas à sessão Colab, disponibilidade dos dados e ausência de incompatibilidades; não são medições. Os dados e anotações podem ser reutilizados. Os dois detectores precisam de novos treinos iniciados dos pesos pré-treinados YOLO26s, sem retomar `last.pt` de YOLO11m.

Vale testar como candidato mais leve. Não há evidência suficiente para promovê-lo como substituto definitivo. A troca envolve família **e tamanho** (11m → 26s); não é uma comparação entre modelos de mesma capacidade.

## O que precisa mudar

| Parte | Alteração prevista | Custo/risco |
| --- | --- | --- |
| Dataset | Reutilizar YOLO TXT/YAML e splits; manter IDs próprios de cada estágio | Baixo; validar os recortes existentes |
| Inicialização | Há seis ocorrências de `yolo11m.pt`: configuração, busca, treino final e três treinos dos estágios | Baixo; mudar apenas os caminhos do fluxo escolhido e registrar o modelo |
| Dependências | Confirmar `YOLO('yolo26s.pt')`, treino, validação e inferência CPU em Colab limpo com `ultralytics==8.4.212` | Compatibilidade da versão fixada ainda não comprovada; fixar outra versão somente se necessário |
| Artefatos | Novos identificadores e diretórios para busca, estágio 1 e estágio 2; checkpoints explícitos na inferência | Baixo; os estágios atuais não usam `RUN_ID` |
| API | Manter `YOLO`, `train`, `val`, `predict` e leitura de `Results.boxes.xyxy/cls/conf` | Interface de alto nível compatível na documentação atual; verificar na versão escolhida |
| Treinamento | Retreinar estágio 1 e estágio 2; manter AdamW, resolução e augmentations inicialmente | Principal custo computacional; reavaliar hiperparâmetros em validação |
| Inferência | Validar modo de detecção/NMS, limiares, cores, resolução e latência página + recortes | Moderado; não há exportação ONNX ou consumidor de tensores brutos neste notebook |

A documentação oficial mantém a interface Python entre famílias e oferece pesos de detecção `yolo26s.pt`. Também descreve modos com NMS e sem NMS: registrar explicitamente o modo escolhido e avaliar o mesmo modo que será implantado. Se futuramente houver exportação, validar o contrato dos tensores; compatibilidade de `Results` não implica compatibilidade de saída bruta. Fontes: [modelo YOLO26](https://docs.ultralytics.com/models/yolo26/) e [API Python](https://docs.ultralytics.com/usage/python/).

## Tamanho e inferência: referência externa

Benchmarks oficiais em COCO, entrada 640, não medidos em provas:

| Métrica | YOLO11m atual | YOLO26s candidato |
| --- | ---: | ---: |
| Parâmetros (milhões) | 20,1 | 9,5 |
| FLOPs (bilhões) | 68,1 | 20,9 |
| CPU ONNX (ms) | 183,2 | 87,2 |
| T4 TensorRT 10 (ms) | 4,7 | 2,5 |
| mAP50–95 COCO | 51,5 | 48,6 |

Na tabela, o candidato tem aproximadamente **53% menos parâmetros** e **69% menos FLOPs**, com menor latência, mas **2,9 pontos a menos de mAP COCO**. Esses números não predizem recall de `response` nem tempo/memória de treino a 1024/1280. Os valores YOLO26 de parâmetros/FLOPs são do modelo fundido com ramo não utilizado removido; o checkpoint completo de treino pode ser maior. As velocidades YOLO26 usam a cabeça sem NMS. Fonte: [comparação oficial](https://docs.ultralytics.com/compare/yolo26-vs-yolo11/) e [condições do benchmark YOLO26](https://docs.ultralytics.com/models/yolo26/).

## Tempo de treinamento e dinheiro

Para o caminho de dois estágios otimizado, o orçamento máximo atual é **150 épocas do estágio 1 + 200 do estágio 2**, antes de early stopping. O treino inicial de 50 épocas do estágio 2 é uma alternativa, não requisito para inicializar o otimizado. A busca original de 10 × 50 épocas e treino final de 150 épocas também não são pré-requisitos para os dois estágios.

Executar todas as células pode disparar até 1.050 épocas de treinos com datasets/resoluções diferentes. Não é necessário reproduzir esse custo para avaliar a migração. A comparação mínima é treinar e avaliar os dois estágios selecionados, aproveitando um baseline YOLO11m somente se houver checkpoints e métricas reproduzíveis.

O log preservado mostra Tesla T4, batch 4 e execução parcial da célula de 200 épocas, chegando à época 50; há trechos com cerca de 80 segundos de treino e 3–5 segundos de validação por época. Não há duração completa de ambos os estágios nem medição YOLO26s. Isso impede uma previsão confiável de GPU-horas ou de economia percentual. A memória registrada também é do YOLO11m, não uma estimativa validada para YOLO26s.

Medir no Colab, após aquecimento, o tempo médio de época de cada estágio, incluindo validação, com GPU, batch e resoluções registrados. Estimar:

`GPU-horas ≈ (150 × segundos_por_epoca_estagio1 + 200 × segundos_por_epoca_estagio2) / 3600 + preparação/avaliação`

Multiplicar pelas execuções realmente necessárias e pelo preço efetivo da sessão. Retreinar também o baseline acrescenta seu próprio orçamento. **Não foi cotado preço de Colab nem consumido crédito nesta análise.** Não usar a redução de FLOPs de inferência como fator de redução do tempo de treino.

## Pontos existentes que afetam a comparação

1. O estágio 2 inclui elementos pelo centro e limita centro/largura/altura separadamente, sem fazer a interseção geométrica da caixa com o recorte. Pode produzir caixas que ultrapassam os limites. Validar antes de atribuir diferenças de qualidade ao modelo.
2. A geração de recortes não limpa arquivos de execuções anteriores. Usar destinos novos para evitar sobras.
3. A inferência seleciona diretórios por ordenação textual, que não representa necessariamente a execução mais recente ou melhor. Fixar os dois checkpoints comparados.
4. A inferência não fixa `imgsz` dos estágios, embora os treinos usem 1024 e 1280; a API recebe arrays convertidos para RGB, enquanto a entrada NumPy documentada usa OpenCV/BGR. Verificar cores e dimensões antes de comparar.
5. O treino do estágio 2 usa questões anotadas como recortes; a produção usa questões preditas. Métricas separadas não medem perdas acumuladas. A última célula apenas desenha resultados de um JPG aleatório, sem avaliação quantitativa integrada.
6. A saída salva é parcial. O nome de uma célula contendo “produção” não atesta validação operacional. Nem o notebook nem a troca de modelo implementam associação de letras/números ou cálculo de nota.

## Comparação recomendada

1. Em Colab limpo, confirmar versão/dependências e treino curto de ambos os estágios, além de inferência CPU. Para correções determinísticas nos recortes, escrever primeiro testes sintéticos de limites e remapeamento.
2. Usar os mesmos splits e dados, resoluções e receita AdamW na primeira comparação. Não combinar a troca de modelo com MuSGD ou nova resolução; estudar essas mudanças depois, se necessário.
3. Selecionar usando validação: recall de questões, precisão/recall e mAP por classe, especialmente falsos positivos/negativos de `response`; medir também detecções do estágio 2 projetadas na página usando recortes preditos.
4. Medir latência completa por página (mediana e p95), memória de pico e tempo de treino no mesmo hardware. Carregar modelos uma vez para medir o serviço contínuo e registrar separadamente o carregamento; hoje a função os carrega a cada chamada.
5. Definir tolerância de perda de recall antes da seleção, com prioridade para não perder marcações. Preservar teste para a avaliação final; não selecionar a arquitetura pela imagem aleatória de teste.

Validação desta entrega: notebook copiado byte a byte, hash de origem conferido, JSON e sintaxe Python inspecionados sem executar células. Não foram executados treino, avaliação estatística, inferência, testes de recortes ou exportação. A arquitetura oficial permanece YOLO11m.
