# AGENTS.md

## Contexto do projeto

- O projeto é uma aplicação de visao computacional para correção de provas de múltipla escolha.
- Mantenha cada tipo de código na área correspondente: interface no front, serviços e regras de negócio no backend, e código de IA e modelos em MLOps.

## Divisão por área

- **Front:** implemente a interface usando Vue 3. Antes de planejar, criar, alterar ou revisar código, testes, dependências ou configuração do front, leia e siga `docs/front/CODING.md`. Para telas, componentes e estilos, leia e siga também `docs/front/DESIGN.md`. Registre specs e tarefas em `docs/front/`.
- **Backend:** implemente serviços e regras de negócio usando Python. Registre specs e tarefas em `docs/backend/`.
- **MLOps:** mantenha em `mlops/` todo código relacionado à criação, ajuste, fine-tuning e transferência de aprendizado de modelos. Registre specs e tarefas em `docs/mlops/`.

## Compatibilidade de MLOps

- Mantenha um único código Python versionado que possa ser executado no Google Colab e localmente.
- Trate GPU como recurso opcional. O código deve continuar utilizável por participantes sem uma RTX 3060, incluindo execução sem GPU quando necessária.
- Registre nas instruções de uso como executar o mesmo código nos dois ambientes e quais recursos são opcionais.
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
