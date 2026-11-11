# Gestão de Provas e Construtor de Gabarito

- **ID:** FRONT-002
- **Status:** concluída
- **Responsável:** Front
- **Última atualização:** 2026-11-11
- **Relacionadas:** [FRONT-001](../001-foundation/spec.md) · [BACKEND-002](../../backend/002-exam-management/spec.md)

## Objetivo

Permitir ao professor criar uma prova, configurar as alternativas de cada questão, salvar um gabarito em rascunho e publicar o gabarito completo.

## Problema

A navegação da Spec 01 oferece uma tela provisória para criar gabaritos. O professor ainda precisa de um fluxo para selecionar respostas, identificar pendências e retomar um rascunho.

## Escopo

- Formulário de criação, acesso ao detalhe pela listagem, grade de gabarito, salvamento e publicação.

## Fora de escopo

- Alteração do total ou do padrão global de uma prova existente.
- Autenticação, upload, correção automática e MLOps.

## Requisitos

- **REQ-001** — Em `/provas/novo`, oferecer campos rotulados para título, total de questões e padrão global, com prévia do intervalo, como `A–D`. Após criar, abrir `/provas/:id`. Na lista paginada de `/provas`, vincular cada título ao detalhe.
- **REQ-002** — Ordenar a grade por número. Cada questão oferece um seletor de 2 a 26 alternativas, **Usar padrão da prova**, bolhas de seleção única e **Limpar resposta**. Ao reduzir a contagem, preservar uma resposta ainda válida. Se sair do intervalo, limpar e anunciar a alteração somente para aquela questão.
- **REQ-003** — Mostrar a quantidade de pendências e estados de carregamento, alterações por salvar, salvamento, sucesso e erro. **Salvar gabarito** envia a matriz inteira, inclusive com respostas pendentes. Em caso de erro, manter as alterações locais e oferecer nova tentativa explícita. Exibir falha inicial de consulta com recuperação e mensagem de prova inexistente para `404`.
- **REQ-004** — Habilitar **Publicar prova** quando todas as respostas estiverem preenchidas e a matriz exibida estiver salva. Após a confirmação do servidor, mostrar a grade em modo de leitura.
- **REQ-005** — Preservar o shell e aplicar os tokens existentes de superfície clara, borda fina, tipografia, Action Blue e foco. Usar rádios nativos agrupados e rotulados por questão, seleção perceptível além da cor e alvos de 44 × 44 px ou maiores. Quebrar linhas de bolhas em ordem alfabética.

## Evolução da Spec 01

A tela provisória de criação em `/provas/novo` agora configura o título, o total e o padrão global. A lista de provas mantém sua paginação e seus dados de resumo, ligando cada título ao editor. O fluxo de detalhe e gabarito deste documento implementa o contrato canônico de [BACKEND-002](../../backend/002-exam-management/spec.md), incluindo salvamento explícito, pendências e publicação separada.

## Contratos e interfaces

A [spec do backend](../../backend/002-exam-management/spec.md#contratos-e-interfaces) define o contrato HTTP. Regenerar os tipos a partir do snapshot OpenAPI versionado. Reutilizar o cliente HTTP da fundação, Vue Router com importação dinâmica, Vue 3 com Composition API e TypeScript, e TanStack Vue Query.

Manter a matriz editável como estado local separado da consulta de detalhe para que uma resposta de rede não apague alterações em andamento. Cancelar consultas de rotas abandonadas e impedir envios duplicados ou operações simultâneas de salvamento e publicação. Ao confirmar uma mutação, usar a resposta para atualizar o detalhe e invalidar a lista paginada. Em erros de envio com resultado incerto, manter o formulário e permitir consultar a lista ou o detalhe antes de reenviar. Preservar a navegação por teclado e o gerenciamento de foco do shell. Anunciar o status de salvamento e mudanças de resposta em região acessível.

## Critérios de aceite

- **AC-001** — Criar uma prova pelo formulário, abrir o detalhe e voltar a ele pela listagem. Entradas inválidas têm indicação junto ao campo e uma submissão pendente bloqueia novos envios.
- **AC-002** — Configurar uma questão com 26 alternativas, selecionar `Z`, reduzir a contagem e confirmar a limpeza e o anúncio apenas daquela questão. Confirmar que reduzir uma contagem preserva uma resposta dentro do intervalo. Verificar **Usar padrão da prova** e **Limpar resposta**.
- **AC-003** — Salvar rascunho com pendências, preservar alterações após falha de rede, tentar novamente e recarregar para verificar a persistência. Respostas de consultas antigas não substituem a prova atual.
- **AC-004** — Verificar que o controle de publicação permanece indisponível com pendências ou alterações locais. Após salvar a matriz completa, publicar e recarregar a prova em modo de leitura.
- **AC-005** — Verificar teclado, rótulos, foco, anúncios e alvos de toque. A 320 px, uma questão com 26 opções permanece legível, sem rolagem horizontal. Verificar também os breakpoints da Spec 01.
- **AC-006** — Conferir tipos gerados, testes de componente e integração com API real em Compose. Inspecionar chunks e registrar uma medição Lighthouse do editor com ambiente, métricas e limitações.

## Dependências

- [BACKEND-002](../../backend/002-exam-management/spec.md) e seu OpenAPI.
- [Orientações técnicas](../CODING.md) · [Guia visual](../DESIGN.md) · [Tarefas](tasks.md).

## Dúvidas pendentes

Nenhuma.
