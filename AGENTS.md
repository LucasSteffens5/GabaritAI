# AGENTS.md

## Contexto do projeto

- O projeto é uma aplicação de visão computacional para correção de provas de múltipla escolha.
- Mantenha cada tipo de código na área correspondente: interface no front, serviços e regras de negócio no backend, e código de IA e modelos em MLOps.

## Divisão por área

- **Front:** implemente a interface usando Vue 3. Antes de planejar, criar, alterar ou revisar código, testes, dependências ou configuração do front, leia e siga `docs/front/CODING.md`. Para telas, componentes e estilos, leia e siga também `docs/front/DESIGN.md`. Registre specs e tarefas em `docs/front/`.
- **Backend:** implemente serviços e regras de negócio usando Python. Registre specs e tarefas em `docs/backend/`.
- **MLOps:** mantenha em `mlops/` todo código relacionado à criação, ajuste, fine-tuning e transferência de aprendizado de modelos. Registre specs e tarefas em `docs/mlops/`.

NUNCA Altere nada no drive sem a explicita permissao
## Ambiente de execução

- **Front e Backend:** use Docker Compose para desenvolvimento, instalação de dependências, geração de artefatos e verificações. Não instale nem execute seus runtimes no host. Consulte o README para comandos. Dentro da rede Compose, processos escutam em `0.0.0.0`; portas publicadas no host ficam restritas a `127.0.0.1`.
- **MLOps:** siga o runtime definido pela spec da funcionalidade. MLOPS-001 mantém um notebook YOLO26m autossuficiente no Colab; MLOPS-002 define a pipeline compartilhada YOLO26m para Colab e Docker local com GPU ou CPU. Dados privados, datasets grandes e pesos permanecem fora do Git.

## Boas práticas gerais de codificação

- **KISS e YAGNI:** implemente a solução mais simples que atende aos requisitos atuais. Introduza abstrações, extensões e infraestrutura quando houver uma necessidade concreta documentada.
- **Coesão e baixo acoplamento:** mantenha funções e módulos com responsabilidades claras. Separe regras de domínio de interface, persistência, rede e frameworks; explicite dependências nas fronteiras.
- **SOLID:** aplique os princípios proporcionalmente à necessidade, inclusive em funções e módulos, sem exigir classes ou hierarquias. Mantenha uma responsabilidade por unidade (SRP), use pontos de extensão quando houver variação real (OCP), preserve os contratos ao substituir implementações (LSP), exponha interfaces pequenas para cada consumidor (ISP) e faça regras de negócio dependerem de contratos em vez de detalhes de infraestrutura (DIP).
- **DRY:** mantenha regras de negócio e contratos em uma fonte de verdade. Extraia duplicação quando representar o mesmo conceito; preserve código separado quando apenas parecer semelhante.
- **Legibilidade:** use nomes que expressem intenção, funções coesas, tipos nos contratos e constantes para valores com significado de domínio. Comente decisões, restrições e motivos que o código não esclarece.
- **Contratos e validação:** valide entradas nas fronteiras, explicite formatos e invariantes e trate estados inválidos. Preserve compatibilidade entre front, backend e inferência; documente mudanças de contrato nas specs das áreas envolvidas.
- **Erros e recursos:** trate falhas esperadas com mensagens úteis e preserve contexto para diagnóstico. Use gerenciamento de recursos e libere arquivos, conexões e tarefas; configure limites e timeouts para operações externas.
- **Segurança e privacidade:** mantenha segredos fora do código e use configuração por ambiente. Minimize dados pessoais em arquivos, fixtures e logs; use dados sintéticos ou anonimizados nos testes. Valide arquivos enviados por conteúdo, formato e tamanho e controle o acesso a provas, gabaritos e resultados.
- **Desempenho:** meça antes de otimizar e registre as condições da comparação. Considere tempo, memória e custo de processamento nas decisões, especialmente para imagens e execução em CPU.

## TDD e estratégia de testes

- Para regras de negócio, transformações de dados e comportamentos automatizáveis novos ou alterados, use TDD: escreva um teste de comportamento, execute e confirme a falha pelo motivo esperado (red), implemente o mínimo para passar (green) e refatore mantendo a suíte verde (refactor).
- Ao corrigir um defeito reproduzível, adicione primeiro um teste de regressão que demonstre o problema. Quando a reprodução automatizada não for viável, registre o cenário e a verificação realizada.
- Teste contratos e resultados observáveis, com casos representativos de sucesso, limites e falhas. Evite testes presos a detalhes internos, mocks excessivos e metas de cobertura sem relação com o risco.
- Priorize testes unitários rápidos para lógica isolada, testes de integração nas fronteiras e poucos testes ponta a ponta para fluxos críticos. Isole rede, relógio, aleatoriedade e arquivos temporários para obter testes independentes e repetíveis.
- Em mudanças exclusivamente documentais, visuais ou experimentos exploratórios de ML, use verificações adequadas ao artefato e registre-as; TDD se aplica à lógica determinística de suporte, enquanto a qualidade do modelo exige avaliação empírica.
- Execute as verificações existentes pertinentes à alteração, incluindo testes, lint, tipos e build quando disponíveis. Informe comandos, resultados e limitações; diferencie verificações não executadas de verificações aprovadas.

## Boas práticas do front

As convenções de implementação permanecem em `docs/front/CODING.md`, e as de aparência em `docs/front/DESIGN.md`. Aplique também:

- Mantenha componentes focados na apresentação e interação; isole acesso à API e lógica reutilizável nos módulos e composables correspondentes. A correção oficial e a autorização de acesso pertencem ao backend.
- Defina estados de carregamento, vazio, sucesso e erro para operações assíncronas. Evite envios duplicados e resultados obsoletos quando uma nova requisição substituir a anterior.
- Trate conteúdo externo como não confiável; prefira a interpolação segura do Vue e sanitize HTML quando sua renderização for indispensável. Mantenha credenciais privadas no backend.
- Teste componentes pelas interações do usuário, rótulos, eventos e estados visíveis. Cubra fluxos críticos, como envio de prova e consulta de resultado, conforme forem implementados.
- Verifique acessibilidade por teclado, foco, rótulos e comunicação de erros, além da responsividade dos fluxos alterados, respeitando os guias do front.

## Boas práticas do backend

- Use Python com tipagem nos contratos e nas funções públicas. Siga as convenções e ferramentas de formatação e análise presentes na configuração do projeto.
- Separe transporte HTTP, serviços de aplicação, regras de domínio e acesso a dados conforme a complexidade real. Mantenha cálculos de notas e validações de gabarito testáveis sem servidor ou banco.
- Valide dados e permissões no servidor em cada operação pertinente. Use consultas parametrizadas ou os recursos seguros da camada de persistência e retorne erros consistentes, sem expor rastros internos ou segredos.
- Proteja gravações relacionadas com transações. Quando houver persistência, versione mudanças de esquema e documente sua aplicação e recuperação; defina o comportamento de reenvios e retries para evitar correções duplicadas.
- Isole processamento pesado de imagens e inferência do tratamento de requisições quando os limites de tempo exigirem. Adote filas e workers somente quando essa necessidade estiver demonstrada.
- Teste regras de pontuação, entradas inválidas, permissões e integração com persistência e inferência. Use dependências substituíveis nos testes unitários e recursos isolados nos testes de integração.
- Registre identificadores e contexto suficientes para diagnosticar uma correção, preservando a privacidade das provas e dos participantes.

## Boas práticas de MLOps

- Separe preparação de dados, treinamento, avaliação e inferência em funções ou módulos reutilizáveis. Use notebooks como entrada para o código versionado, mantendo a lógica reutilizável em arquivos Python de `mlops/`.
- Registre origem, licença, versão e critérios de anotação dos dados. Valide imagens e rótulos e mantenha dados sensíveis, datasets grandes e pesos fora do Git; documente como obter os artefatos autorizados.
- Separe treino, validação e teste antes de ajustar pré-processamento ou aumentar dados. Agrupe páginas, recortes e variações da mesma prova ou origem para evitar vazamento entre conjuntos; ajuste transformações apenas com o treino.
- Use validação para selecionar modelos e hiperparâmetros e preserve o teste para a avaliação final. Compare com um baseline simples, usando métricas ligadas à correção de provas, além de latência e memória no ambiente alvo.
- Registre configuração, seeds, versões de dependências, dados, código e artefatos de cada experimento relevante. Informe limites de reprodutibilidade quando houver operações não determinísticas.
- Mantenha o mesmo contrato de pré-processamento e saída no treinamento e na inferência, incluindo dimensões, canais, normalização e mapeamento de classes. Versione esse contrato com o modelo.
- Teste carregamento, transformações, formatos e casos inválidos com amostras pequenas e sintéticas; inclua uma verificação rápida de inferência em CPU. Avalie a qualidade estatística em separado, com critérios e tolerâncias definidos na spec.
- Defina nas specs o tratamento de marcações ambíguas e imagens ilegíveis, incluindo limiares validados e encaminhamento para revisão humana quando necessário. Registre a versão do modelo e os parâmetros usados para rastrear o resultado.

### Compatibilidade de MLOps

- Mantenha o código Python reutilizável versionado em `mlops/`; use Colab, Docker local ou ambos conforme definido pela spec.
- Trate GPU como recurso opcional. O código deve continuar utilizável por participantes sem uma RTX 3060, incluindo execução sem GPU quando necessária.
- Registre nas instruções de uso como executar cada entrada e quais recursos são opcionais.
- Escolha frameworks e detalhes de implementação de IA nas specs das funcionalidades, sem presumir uma tecnologia neste arquivo.

## Orientações do projeto

- Siga Conventional Commits nas mensagens de commit, no formato `<tipo>(<escopo opcional>): <descrição>`; use tipos como `feat`, `fix`, `docs`, `style`, `refactor`, `perf`, `test`, `build`, `ci`, `chore` e `revert` conforme a mudança, commits sempre em ingles.
- Nomeie branches com `<tipo>/<descricao-curta-em-kebab-case>`, sempre em ingles usando o mesmo vocabulário de tipos ex: `docs/design-guidelines`.
- Faça cada alteração em uma branch própria; não desenvolva diretamente em `main`.
- Antes de alterar arquivos, examine a estrutura, a documentação e as configurações existentes; siga os padrões já adotados no projeto.
- Mantenha as alterações focadas no pedido e preserve comportamentos não relacionados.
- Prefira soluções simples e consistentes com as dependências e ferramentas já presentes. Adicione dependências somente quando necessário.
- Atualize a documentação quando uma alteração mudar o uso, a configuração ou o comportamento do projeto.
- Ao concluir, resuma os arquivos alterados e informe as verificações realizadas e seus resultados.
- Sempre limpe residuos do docker que nao estejam mais sendo utilizados ou de spec anteriores durante desenvolvimento. Faca um step de limpeza sempre depois de comitar tudo e abrir pr
## Pipeline YOLO26 autossuficiente

Para MLOPS-001, mantenha a lógica no notebook YOLO26m autossuficiente de `mlops/notebooks/`, sem módulos Python externos do projeto, e execute treino e experimentos no Colab. A pipeline compartilhada MLOPS-002 pode usar o núcleo versionado e execução local com Docker.
