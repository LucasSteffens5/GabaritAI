# Painel de Resultados e Espelho de Correção por Aluno

- **ID:** FRONT-005
- **Status:** concluída
- **Última atualização:** 2026-12-08
- **Responsável:** Front
- **Última atualização:** 2026-11-11
- **Relacionadas:** [FRONT-003](../003-batch-upload-quality-gate/spec.md) · [FRONT-004](../004-grading-review/spec.md) · [BACKEND-005](../../backend/005-exam-results/spec.md)

## Objetivo

Permitir que o professor consulte o desempenho da turma e confira como cada resposta foi corrigida, com a foto e o gabarito no mesmo espelho.

## Problema

A rota de resultados é provisória. Depois da triagem e da revisão, o professor ainda não tem uma visão consolidada nem consegue auditar a correção de um aluno.

## Escopo

- Seleção de prova publicada, cards de resumo, tabela filtrável e paginada e diálogo com o espelho da submissão.

## Fora de escopo

- Editar gabaritos ou decisões, recalcular notas no navegador e exportar resultados.

## Requisitos

- **REQ-001** — Ativar a rota lazy `/resultados` no shell e reusar o padrão de seleção de prova publicada com `examId` na URL. Exibir total de submissões, corrigidas, média, maior e menor nota, fotos reprovadas e pendências de revisão. Os cards representam a prova inteira e não mudam com os filtros da tabela. Distinguir zero de **Sem notas** e explicar que as submissões aguardando processamento entram no total, mas ficam fora da tabela.
- **REQ-002** — Mostrar aluno, acertos/total, percentual, nota e status. Usar os rótulos **Corrigida**, **Em revisão** e **Foto reprovada**, com destaque visual para os dois últimos. Mostrar **—** para pontuação indisponível. Aplicar busca e filtro de status no servidor, assim como a paginação; voltar à primeira página ao alterar prova, busca ou filtro. Distinguir ausência de seleção, prova indisponível, carregamento, erro com nova tentativa, ausência de resultados e filtro sem correspondência. Evitar exibir respostas obsoletas após a troca de seleção.
- **REQ-003** — Abrir o diálogo somente leitura pelo botão **Ver espelho**. Consultar o detalhe sob demanda, exibir a foto ao lado das questões a partir de 834 px e empilhar abaixo desse ponto. Mostrar a leitura original, a resposta considerada e a alternativa do gabarito. Exibir **Revisada manualmente** quando houver decisão, inclusive quando ela confirmar a leitura. Usar verde para **Acerto** e vermelho para **Erro**, sempre com rótulo textual. Distinguir **Aguardando revisão**, **Sem leitura**, **Em branco** e **Anulada**. Mostrar os motivos da reprovação da foto. Oferecer nova tentativa para falhas de detalhe e de imagem separadamente; se só a imagem falhar, manter as questões visíveis.
- **REQ-004** — Seguir os tokens de superfície, tipografia, espaçamento e foco do guia visual. Reservar azul para ações e usar verde e vermelho apenas como sinais semânticos. Reusar o padrão de diálogo nativo, com título acessível, fechamento por Escape e botão, foco dentro do diálogo e retorno ao acionador. Garantir alvos de pelo menos 44 × 44 px, anúncios de carregamento e erro e ausência de rolagem horizontal a 320 px.

## Contratos e interfaces

Consumir o [contrato HTTP de BACKEND-005](../../backend/005-exam-results/spec.md#contratos-e-interfaces) pelo cliente existente e usar os tipos gerados pelo OpenAPI. Resolver `image_url` pela origem da API. Exibir os números em português do Brasil e usar os valores e a classificação oficiais retornados pelo backend.

Manter Vue 3, Composition API e `<script setup lang="ts">`. Usar TanStack Vue Query com chaves por prova para o resumo, por prova e parâmetros para a listagem e por ID de submissão para o detalhe. Quando a prova mudar, fechar o espelho e deixar de exibir dados da seleção anterior. No espelho, usar `manual_override` para o selo e `is_correct` para a classificação. Quando o acerto e a opção efetiva forem nulos, rotular como **Aguardando revisão** se houver leitura pendente; sem leitura, rotular como **Sem leitura**.

## Critérios de aceite

- **AC-001** — Selecionar uma prova e recarregar a página preservando a seleção. Conferir que os cards não mudam com os filtros, que zero e nota ausente são distintos e que carregamento, erro, prova indisponível e ausência de resultados têm mensagens próprias.
- **AC-002** — Buscar aluno, filtrar por status e navegar entre páginas. Confirmar retorno à primeira página ao alterar critérios, estado sem correspondência e isolamento de respostas ao trocar de prova.
- **AC-003** — Abrir o espelho e conferir foto, gabarito, leitura, resposta considerada, selo e classificação. Simular falhas independentes de detalhe e imagem e verificar nova tentativa, navegação por teclado, fechamento por Escape e retorno de foco.
- **AC-004** — Validar o fluxo com API real e fotos sintéticas via Compose, incluindo submissões corrigidas, em revisão e com foto reprovada. Conferir a 320 px e nos dois lados do breakpoint de 834 px.

## Dependências

- [BACKEND-005](../../backend/005-exam-results/spec.md) e seu OpenAPI · [Orientações técnicas](../CODING.md) · [Guia visual](../DESIGN.md) · [Tarefas](tasks.md) · [Comandos Compose](../../../README.md).

## Dúvidas pendentes

Nenhuma.
