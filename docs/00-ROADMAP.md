# Roadmap do MVP

## Objetivo

Colocar o professor no fluxo local de cadastro da prova, envio de fotos, correção automática conservadora, revisão e consulta das notas. A demonstração depende de uma leitura real do checkpoint em CPU.

## Progresso

- [x] Criar estrutura base de frontend e backend.
- [x] Criar documentos de arquitetura, trabalho e aceite.
- [x] Adicionar fluxo de cadastro de prova e gabarito.
- [x] Adicionar upload, fila local persistida, revisão e resultados.
- [x] Executar testes unitários dentro das imagens do projeto.
- [x] Construir e abrir a aplicação em Docker.
- [x] Carregar `peso-roboflow/weights.pt` em CPU e revisar uma leitura real.
- [x] Fazer uma correção automática real de ponta a ponta.
- [x] Corrigir problemas encontrados na validação; aceite responsivo continua pendente.

## Etapas

### P0 — Leitor e fluxo demonstrável

- [x] Implementar adaptador RF-DETR e classificação de respostas por número esperado.
- [x] Confirmar que `RFDETRSmall` carrega o checkpoint atual em CPU com quatro camadas no decoder.
- [x] Conferir classes e caixas retornadas para uma fotografia real da base v4.
- [x] Confirmar extração OCR dos números 67 e 70 em uma foto real.
- [ ] Confirmar associação local das alternativas, inclusive em duas colunas.
- [x] Criar prova, revisar gabarito, salvar rascunho e publicar.
- [x] Enviar lote de fotografias com identificador do aluno.
- [x] Processar fotos em série e persistir o estado da fila.
- [x] Revisar vínculos e respostas, registrar notas e espelho.
- [x] Corrigir defeitos encontrados nos testes unitários e na execução Docker.

### P1 — Robustez e acabamento

- [x] Validar tamanho, tipo e dimensões da fotografia.
- [x] Exibir e permitir substituir fotografia recusada.
- [x] Aprovar manualmente uma fotografia de baixa qualidade com responsável e justificativa.
- [x] Aprovar fotografia recusada diretamente na linha do lote e mostrar o motivo de recusa.
- [x] Exibir resumo, filtro, busca e espelho individual.
- [ ] Fazer verificação manual das telas em celular e concluir a revisão visual.
- [x] Confirmar persistência da prova, foto e nota após reinício.
- [ ] Simular e verificar retomada de uma tarefa interrompida.

## Fora desta versão

- Login, múltiplos professores e sincronização remota.
- Treinamento, exportação de modelo ou mudança em `mlops/`.
- Banco ou fila distribuídos, app mobile nativo e exportação de relatórios.
- Leitura automática de nomes, páginas múltiplas e gabaritos de texto livre.

## Critério de conclusão

Consulte [Aceite da demonstração](07-ACEITE.md). Caixas deste arquivo só serão marcadas após execução e confirmação correspondentes.
