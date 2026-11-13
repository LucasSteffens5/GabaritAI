# Upload em Lote e Quality Gate de Imagens

- **ID:** FRONT-003
- **Status:** concluída
- **Responsável:** Front
- **Última atualização:** 2026-11-12
- **Relacionadas:** [FRONT-001](../001-foundation/spec.md) · [FRONT-002](../002-exam-management/spec.md) · [BACKEND-003](../../backend/003-batch-upload-quality-gate/spec.md) · [BACKEND-006](../../backend/006-real-image-quality-gate/spec.md)

## Objetivo

Permitir ao professor enviar uma foto por aluno, acompanhar a transferência e resolver reprovações antes da futura correção.

## Problema

A rota `/upload` é provisória. O professor ainda não consegue preparar um lote, retomar a triagem de uma prova ou substituir uma foto reprovada.

## Escopo

- Seleção de prova publicada, preparação e envio do lote, triagem, ampliação da foto, substituição e exclusão de submissões reprovadas.

## Fora de escopo

- Identificação automática de alunos, avaliação da imagem no navegador, correção automática e resultados.

## Requisitos

- **REQ-001** — Ativar `/upload` no shell. Oferecer seletor de provas publicadas e ação **Enviar fotos** no detalhe publicado, com destino `/upload?examId=<uuid>`. Validar a prova pela API e manter a seleção na URL. Exibir carregamento, lista vazia, erro recuperável e prova indisponível.
- **REQ-002** — Oferecer zona de arrastar e soltar e seletor nativo múltiplo. Usar o mesmo fluxo nos dois casos. Mostrar cada foto selecionada com campo obrigatório de identificação e ação para remover ou trocar o arquivo. Informar formatos e limites do backend. Mostrar progresso real por bytes, progresso indeterminado se o total não estiver disponível e **Validando imagens…** após o envio dos bytes. Bloquear envios duplicados enquanto a operação estiver em andamento.
- **REQ-003** — Retirar da seleção as fotos persistidas. Preservar os itens com erro técnico, seus identificadores e as mensagens para correção individual. Se a resposta tiver resultado incerto, manter a seleção e oferecer atualização da listagem antes do reenvio explícito.
- **REQ-004** — Mostrar as imagens persistidas em **Prontas para Correção** (`APPROVED`) e **Reprovadas no Quality Gate** (`REJECTED`). Exibir **Aguardando avaliação** para registros legados `PENDING`. Oferecer **Carregar mais** enquanto houver páginas. Se houver contagem parcial, identificá-la como quantidade carregada.
- **REQ-005** — Mostrar todos os motivos retornados pelo backend em badges textuais. Para reprovadas, oferecer **Ampliar foto** em diálogo, **Reenviar foto** com progresso e **Excluir** com confirmação. Na substituição, atualizar a miniatura e mover o cartão de acordo com o resultado. Em falha, manter o cartão e apresentar a mensagem junto à ação.
- **REQ-006** — Usar o shell, as superfícies claras, as bordas finas, a tipografia e o Action Blue existentes. Exibir a folha inteira nas miniaturas, preservando proporção e reservando espaço para evitar saltos. Usar grade mobile-first com uma coluna até 640 px e seguir os breakpoints do guia. Garantir rótulos, teclado, foco visível, alvos de 44 × 44 px e anúncios de estado. Diálogos têm título, fechamento por Escape e retorno de foco. Se o cartão sair da seção, focar o próximo cartão ou o título da seção.
- **REQ-007** — Para cada motivo de reprovação recebido da API, exibir orientação curta e acionável junto ao badge. Recomendar enquadrar a folha inteira com os quatro cantos visíveis, fotografar de cima com o celular paralelo à folha, iluminar sem sombras ou estabilizar e focar a câmera. Preservar a ação de substituir a foto e os anúncios acessíveis de estado.

## Contratos e interfaces

Usar o [contrato HTTP de BACKEND-003](../../backend/003-batch-upload-quality-gate/spec.md#contratos-e-interfaces) e regenerar os tipos a partir do snapshot OpenAPI. Manter Vue 3 com Composition API e TypeScript, rota lazy e TanStack Vue Query para as consultas por prova. Manter o formulário em estado local.

Encapsular `XMLHttpRequest` no cliente para POST e PATCH e reutilizar a taxonomia de erros existente. Deixar o navegador definir o Content-Type de FormData. Correlacionar respostas do lote pelo índice da seleção enviada. Desativar retries automáticos, cancelar consultas abandonadas e impedir que respostas de uma prova anterior alterem a tela atual. Atualizar a lista após mutações confirmadas. Resolver `image_url` pela origem da API e recarregar a imagem após uma troca confirmada.

| Código da API | Badge |
| --- | --- |
| `BAD_ANGLE` | Ângulo ruim |
| `TOO_DARK` | Muito escura |
| `CROPPED` | Cortada |
| `DAMAGED_OR_BLURRY` | Danificada ou borrada |

## Critérios de aceite

- **AC-001** — Abrir a triagem pela navegação ou pelo detalhe de uma prova publicada, recarregar mantendo a seleção e verificar os estados de carregamento, erro e indisponibilidade.
- **AC-002** — Preparar um lote pelos dois métodos de seleção. Confirmar o pareamento foto–aluno, o progresso por bytes, o estado indeterminado, a validação após transferência e o bloqueio de envio duplicado.
- **AC-003** — Em lote misto, mostrar as fotos salvas nas seções corretas e manter só o arquivo inválido no formulário, com identificador e mensagem. Simular falha de resposta e conferir a atualização da lista antes do reenvio.
- **AC-004** — Consultar registros legados, carregar uma nova página e trocar de prova durante uma consulta. Conferir os badges, a imagem ampliada e seu fechamento por teclado, a mudança de seção após reenvio e a exclusão com confirmação.
- **AC-005** — Verificar foco, rótulos, anúncios, alvos de toque e ausência de rolagem horizontal a 320 px e nos breakpoints do guia. Cobrir o fluxo com fotos sintéticas e API real no Compose, inspecionar chunks e registrar uma medição Lighthouse da triagem.
- **AC-006** — Em reprovações por ângulo, escuridão, corte e desfoque, mostrar a orientação correspondente junto ao motivo. Após reenviar uma foto aprovada, remover o cartão da seção de reprovadas, mostrar em **Prontas para Correção** e comunicar o resultado sem perder o foco do usuário.

## Dependências

- [BACKEND-003](../../backend/003-batch-upload-quality-gate/spec.md) e seu OpenAPI.
- [Orientações técnicas](../CODING.md) · [Guia visual](../DESIGN.md) · [Tarefas](tasks.md).

## Dúvidas pendentes

Nenhuma.
