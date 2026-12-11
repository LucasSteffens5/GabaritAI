# Feedback da leitura automática na revisão

- **ID:** FRONT-007
- **Status:** concluída
- **Relacionadas:** [BACKEND-008](../../backend/008-image-reading-provenance/spec.md) · [MLOPS-004](../../mlops/004-image-answer-fallback/spec.md)

## Objetivo

Explicar ao professor, em português claro, quando a detecção não encontrou uma resposta segura e quais verificações foram executadas.

## Requisitos

- Mostrar o estado `Detecção automática falhou` quando não houver sugestão e orientar a conferência na foto.
- Mostrar a origem (`Detecção YOLO`, `Análise da imagem` ou não registrada em leituras históricas) e se o OCR foi executado.
- Exibir o motivo específico fornecido pelo backend na revisão e no espelho, sem criar uma resposta ou marcar a questão como em branco automaticamente.
- Traduzir motivos históricos da detecção que ainda estejam armazenados no formato antigo; substituir motivos ausentes, técnicos ou desconhecidos por uma explicação segura para o professor.
- Traduzir falhas de rede, tempo limite, cancelamento, resposta inválida, validação, formato/tamanho de arquivo, conflito, recurso ausente, dependência indisponível e erro interno para mensagens claras em português; códigos HTTP 4xx não mapeados recebem uma mensagem geral em português. Não expor mensagens técnicas ou em outro idioma.
- Substituir códigos desconhecidos de reprovação de imagem por uma explicação compreensível e uma orientação geral para reenviar a foto.
- Classificar conteúdo JSON inválido como resposta inesperada do serviço, em vez de informar incorretamente que a conexão falhou.
- Quando houver sugestão, identificá-la como pendente de confirmação humana antes do fechamento da nota.
- Preservar rótulos, foco, leitura por teclado e estado responsivo do fluxo existente.

## Critérios de aceitação

- **AC-001** — Falha sem sugestão fica visualmente explícita e não aparece como resposta em branco.
- **AC-002** — A origem, o estado OCR e motivos específicos aparecem na revisão.
- **AC-003** — Registros antigos sem proveniência exibem uma indicação clara de informação não registrada.
- **AC-004** — Os tipos de falha conhecidos aparecem em português claro; erros desconhecidos usam uma mensagem contextual segura, sem stack trace, código interno ou nome técnico de modelo.
