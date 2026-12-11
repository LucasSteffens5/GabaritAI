# Aprovação manual de fotos recusadas pelo quality gate

## Endpoint

`POST /api/v1/submissions/{id}/quality-override`

O corpo contém `justification`, `responsible_name` e `expected_image_revision`. A resposta retorna o estado atualizado e os dados de auditoria.

## Regras

- Aceitar somente submissões reprovadas pelo quality gate, ainda pendentes de processamento, com a revisão de imagem esperada e sem respostas processadas.
- A aprovação muda o estado efetivo para aprovado e grava data, responsável disponível na sessão e justificativa. Preserva a decisão automática original e todos os seus motivos.
- Uma repetição da confirmação na mesma revisão retorna a aprovação já registrada sem criar nova auditoria. Uma revisão de imagem diferente retorna conflito.
- Substituição de imagem incrementa `image_revision`, reexecuta quality gate, limpa auditoria de aprovação anterior, respostas e decisões manuais; a nova imagem inicia processamento normal apenas se aprovada pela triagem.
- Fotos aprovadas manualmente entram na seleção normal de correção. Nenhuma aprovação de triagem ignora revisão de respostas ou cobertura completa.
- Operações concorrentes usam escrita transacional/condicional para impedir aprovar uma imagem diferente daquela aberta pelo professor.

## Compatibilidade

- Migração preserva status, motivos, imagens e respostas existentes. Registros antigos recebem `image_revision=1` e não têm aprovação manual presumida.
- O status efetivo e os campos de auditoria distinguem aprovação automática de manual. Motivos automáticos permanecem consultáveis mesmo quando o estado efetivo muda.

## Critérios de aceite

1. Aprovação válida e auditada entra no lote padrão.
2. Repetição idempotente não altera responsável, justificativa ou instante inicial.
3. Imagem substituída entre abertura e confirmação é rejeitada por conflito.
4. Foto já processada ou não recusada não pode receber override.
5. Migração mantém registros e resultados legados intactos.
