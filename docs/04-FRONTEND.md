# Frontend

## Fluxo de telas

1. Lista de provas com estado de rascunho ou publicação.
2. Cadastro de título, quantidade e alternativas padrão.
3. Edição de numeração, opções e resposta correta por questão.
4. Envio multipart com miniaturas e identificador por aluno.
5. Foto recusada mostra o motivo e a ação **Aprovar mesmo assim** no acompanhamento do lote.
6. A confirmação apresenta prévia, motivos, alerta sobre a leitura, responsável e justificativa.
7. Foto aprovada entra na fila e o lote atualiza o progresso por consulta HTTP periódica.
8. Revisão de vínculo com seleção retangular do trecho e decisão manual das respostas pendentes.
9. Resultados da turma, busca, situação e espelho da prova individual.

## Experiência

- Interface em português brasileiro, com botões e estados acessíveis por texto.
- Fundo neutro, azul para ações principais, cartões e layout responsivo.
- Erros da API aparecem em mensagem no topo da tela.
- Foto mostra prévia antes do envio.
- Publicação exige confirmação e decisões finais não são alteráveis.
- Uma confirmação explícita aparece antes de salvar uma resposta humana definitiva.
- A aprovação de qualidade mantém visíveis os motivos e registra a decisão do professor.
- Nota ausente aparece como “Sem nota”.

## Checklist de conclusão

- [x] Listar provas e retomar rascunho.
- [x] Selecionar letra válida de acordo com alternativas de cada questão.
- [x] Enviar uma ou várias fotos e identificar alunos.
- [x] Acompanhar lote, revisar pendências e consultar nota.
- [x] Aprovar foto recusada pela linha do lote com prévia e justificativa.
- [x] Abrir foto inteira e registrar região manual de vínculo.
- [x] Exibir erros, resultados vazios, sucesso e progresso com texto.
- [x] Adaptar layout para telas estreitas.
- [x] Rodar build de produção e Vitest.
- [x] Verificar visualmente em computador.
- [ ] Verificar visualmente em celular.

## Limitações conhecidas

Em telas de revisão, o professor escolhe entre os números detectados, seleciona manualmente a região e registra a resposta observada. A tela inicial, o fluxo de fotos e resultados e o espelho foram conferidos manualmente no navegador desktop. O zoom de imagem é feito no espelho com ampliação nativa do navegador, sem ferramenta avançada de contraste. A verificação visual em celular continua pendente.
