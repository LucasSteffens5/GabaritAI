# Tarefas MLOPS-001

- [x] Adotar integralmente o notebook atual enviado em 2026-11-19 como fonte canônica, preservando as saídas e Git LFS.
- [x] Documentar o fluxo adicional de dois estágios e analisar custo de migração para YOLO26s, sem aplicar a migração.
- [ ] Validar os recortes do estágio 2 (limites, caixas parciais, reexecução e splits) com casos sintéticos no Colab.
- [ ] Confirmar checkpoints explícitos, cores e resoluções de inferência dos dois estágios; medir qualidade e latência integrada.
- [x] Substituir infraestrutura antiga por notebook autossuficiente e atualizar documentação.
- [x] Preservar dataset e ignorá-lo no Git.
- [x] Conferir estrutura JSON e sintaxe das células.
- [ ] Confirmar dependências e API da versão fixada em sessão limpa Colab.
- [ ] Executar verificações sintéticas no Colab; ciclo red/green não foi executado nesta entrega.
- [ ] Executar busca curta e verificar checkpoints e retomada real.
- [ ] Executar treino completo, avaliar val/test e registrar métricas e limitações.
- [ ] Transferir manualmente artefatos autorizados.

## Revisão das alterações pendentes — 2026-11-30

- [x] Revisar os dois notebooks e conferir JSON/sintaxe das 14 células de código de cada arquivo, sem executá-las.
- [x] Confirmar SHA-256 do notebook canônico e ausência de saídas herdadas na variante YOLO26m.
- [x] Conferir que a variante mantém a lógica/receitas da origem e altera modelo, versão e destinos conforme sua spec.
- [x] Ampliar o workflow de validação estrutural para todos os notebooks de `mlops/notebooks/`.
- [x] Revisar `pendences.md`: é um backlog de anotação, associação/OCR, avaliação e integração futura; não representa funcionalidade implementada.
- [ ] Executar validações comportamentais, treino e inferência no Colab; verificações estáticas não comprovam compatibilidade nem qualidade.

O notebook canônico recebido permanece intacto. As limitações conhecidas dos recortes, cores/resolução e escolha de checkpoints continuam abertas acima. Front e backend não foram alterados.
