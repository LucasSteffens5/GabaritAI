# Histórico — Interface inicial de Correção e Revisão Manual

- **ID:** FRONT-004
- **Status:** substituída pela entrega concluída FRONT-006
- **Responsável:** Front
- **Última atualização:** 2026-11-11
- **Relacionadas:** [FRONT-001](../001-foundation/spec.md) · [FRONT-002](../002-exam-management/spec.md) · [FRONT-003](../003-batch-upload-quality-gate/spec.md) · [BACKEND-004](../../backend/004-grading-review/spec.md)

> Esta spec registra a primeira interface construída sobre o motor inicial. A tela atual de sugestões YOLO, acompanhamento do lote e fechamento da nota está descrita em [FRONT-006](../006-yolo-answer-review/spec.md).

## Objetivo

Permitir que o professor processe as fotos aprovadas e resolva as questões incertas em sequência, com a foto e os controles de decisão na mesma tela.

## Problema

A triagem termina na aprovação das fotos. A rota de revisão é provisória e o professor ainda não consegue identificar nem resolver leituras incertas.

## Escopo

- Disparo da correção na triagem, aviso com contadores, seleção de prova publicada, visualizador da foto e resolução sequencial.

## Fora de escopo

- Cálculo de nota no navegador, tela de resultados, edição de decisões gravadas e recorte automático por questão.

## Requisitos

- **REQ-001** — Na triagem `/upload?examId=<uuid>`, oferecer **Corrigir fotos aprovadas** para a prova publicada selecionada. A operação vale para toda a prova, incluindo submissões fora da página carregada. Durante a requisição, bloquear novo disparo para a mesma prova e anunciar **Corrigindo fotos…**. Depois da resposta, atualizar submissões e fila. Distinguir lote sem elegíveis, correção sem pendências e erro com opção de tentar novamente.
- **REQ-002** — Exibir na triagem, sempre que houver pendências para a prova selecionada, banner com a quantidade de folhas de resposta e questões que aguardam revisão e ação **Revisar pendências**. Usar os totais da API, inclusive ao retornar à triagem ou abrir uma sessão nova. Aplicar superfície escura, texto claro e `primary-on-dark` para o link, conforme o guia visual. Comunicar a pendência também por texto.
- **REQ-003** — Ativar a rota lazy `/revisao` no shell. Oferecer seletor de provas publicadas e persistir a seleção na URL em `examId`. Validar seleção recebida pela URL. Distinguir ausência de prova selecionada, prova indisponível, carregamento, erro com nova tentativa e fila vazia. Ao entrar, mostrar o primeiro grupo e a primeira questão na ordem da API.
- **REQ-004** — Exibir foto e cartão da questão em duas colunas a partir de 834 px, empilhados abaixo desse ponto. Reservar espaço para a foto e manter sua proporção. Oferecer **Ampliar**, **Reduzir**, **Restaurar enquadramento** e deslocamento por arraste e teclado. Limitar o deslocamento à área ampliada. Preservar o enquadramento entre questões da mesma foto e restaurar o ajuste inicial ao trocar de submissão. Em falha da imagem, oferecer nova tentativa e desabilitar decisões até a foto carregar.
- **REQ-005** — Exibir identificação do aluno, número da questão, hipótese simulada, confiança como percentual e motivo. Mostrar botões apenas para as alternativas de `valid_options`, além de **Em branco** e **Anulada**. Cada botão salva diretamente a decisão correspondente. Enquanto salva, bloquear as ações de resolução. Após confirmação, atualizar os contadores e avançar para a primeira pendência da mesma foto na fila atualizada ou, se a foto saiu da fila, para o primeiro grupo restante.
- **REQ-006** — Em falha recuperável de gravação, manter a questão e a decisão escolhida disponíveis para nova tentativa. Em `409 STATE_CONFLICT`, atualizar a fila, comunicar a alteração e manter a questão ativa se ainda constar da fila. Se o salvamento for confirmado e a atualização da fila falhar, oferecer nova tentativa de carregar a fila. Ignorar efeitos visuais de respostas de outra prova após a troca de seleção.
- **REQ-007** — Reusar tipografia, superfícies, espaçamento e foco do guia visual. Garantir rótulos acessíveis, navegação por teclado, foco visível, controles de pelo menos 44 × 44 px e ausência de rolagem horizontal a 320 px. Anunciar salvamento, erros, contadores atualizados e término da revisão. Ao avançar, focar o título da próxima questão. Ao esvaziar a fila, focar a mensagem final.

## Contratos e interfaces

Usar o [contrato HTTP de BACKEND-004](../../backend/004-grading-review/spec.md#contratos-e-interfaces). Gerar os tipos a partir do snapshot OpenAPI. Usar o cliente HTTP e a taxonomia de erros existentes. Mapear **Em branco** para `BLANK` e **Anulada** para `ANNULLED`. Resolver `image_url` pela origem da API.

Manter Vue 3 com Composition API, `<script setup lang="ts">` e TypeScript. Usar TanStack Vue Query com consultas e invalidações identificadas por prova, estado local para o enquadramento e retries explícitos para as mutações. Após correção ou resolução, atualizar os dados daquela prova. A fila e seus contadores seguem o estado retornado pelo backend.

## Critérios de aceite

- **AC-001** — Disparar a correção de uma prova publicada, bloquear duplo clique, atualizar a triagem e verificar sucesso sem pendências, lote sem elegíveis e falha recuperável.
- **AC-002** — Exibir o banner com os totais retornados mesmo quando apenas parte da listagem foi carregada. Abrir a revisão a partir do banner e do shell, recarregar a página preservando a seleção e verificar prova indisponível, fila vazia e erro de consulta.
- **AC-003** — Renderizar o cartão e as opções de uma questão customizada. Resolver questões consecutivas na mesma foto, avançar para outra foto e concluir a fila com contadores e foco atualizados. Cobrir as ações **Em branco** e **Anulada**.
- **AC-004** — Simular falha na imagem, no PATCH e na atualização da fila após confirmação. Verificar retry adequado, recuperação de conflito e isolamento ao trocar de prova durante uma requisição.
- **AC-005** — Verificar zoom, deslocamento e restauração por teclado e ponteiro, preservação e reinício do enquadramento, anúncios, foco e alvos de toque. Testar em 320 px e nos dois lados do breakpoint de 834 px. Cobrir o fluxo da triagem até o fim da revisão com fotos sintéticas e API real em Compose.

## Dependências

- [BACKEND-004](../../backend/004-grading-review/spec.md) e seu OpenAPI · [Orientações técnicas](../CODING.md) · [Guia visual](../DESIGN.md) · [Tarefas](tasks.md) · [Comandos Compose](../../../README.md).

## Dúvidas pendentes

Nenhuma.
