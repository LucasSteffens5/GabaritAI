# Orientações técnicas do front para o Codex

## Escopo e fluxo obrigatório

Estas orientações se aplicam ao planejamento, à implementação e à revisão do front e de suas ferramentas. Atue com domínio de TypeScript, Node.js, Vite, Vue 3, Vue Router, Pinia, VueUse, Headless UI, Element Plus e Tailwind CSS, respeitando as versões e configurações presentes no projeto.

1. Leia o `AGENTS.md` da raiz, este documento e a especificação da funcionalidade. Examine a estrutura, os scripts, as dependências e as configurações existentes antes de propor alterações.
2. Para trabalho visual, leia também [DESIGN.md](DESIGN.md). Ele define a aparência; este documento define as práticas de implementação. Adapte os componentes das bibliotecas aos tokens e padrões visuais existentes.
3. Registre specs e tarefas conforme o [índice do front](README.md). Limite a implementação ao pedido autorizado: uma solicitação de documentação não autoriza criar a aplicação.
4. Aplique as regras abaixo e finalize com as verificações pertinentes, seus resultados e eventuais limitações.

TypeScript é obrigatório no código do front e nas ferramentas Node.js que o suportam. Backend e MLOps continuam em Python, conforme o `AGENTS.md`; estas orientações não transferem regras de negócio ou modelos para o front.

## Estilo, organização e nomes

- Escreva TypeScript conciso, correto e fácil de manter. Use padrões funcionais e declarativos; não introduza classes no código da aplicação.
- Reutilize lógica por funções, composables e módulos coesos. Use iteração para estruturas repetitivas e evite duplicação, sem criar abstrações sem necessidade.
- Use nomes descritivos. Para estados booleanos, prefira auxiliares como `isLoading`, `hasError` e `canSubmit`.
- Nomeie diretórios com letras minúsculas e hífens, por exemplo `components/auth-wizard`.
- Mantenha em cada arquivo somente conteúdo relacionado à sua responsabilidade: componente, subcomponentes locais, helpers, conteúdo estático e interfaces pertinentes. Extraia responsabilidades independentes para módulos próprios.
- Prefira exports nomeados para funções. Preserve as convenções de export exigidas por arquivos `.vue` e pelas ferramentas.
- Declare funções puras com a palavra-chave `function`. Use exemplos curtos e relevantes quando necessários para explicar contratos ou decisões na documentação.

## TypeScript e Vue

- Prefira `interface` para contratos de objetos, props e estruturas extensíveis. Use `type` quando necessário para uniões, tipos mapeados ou outras construções que interfaces não representam.
- Represente conjuntos de valores com mapas ou objetos `as const`, em vez de `enum`.
- Escreva componentes Vue com Composition API e `<script setup lang="ts">`, com props e eventos tipados. A orientação funcional deve ser aplicada nesse formato de componente, sem exigir componentes de renderização sem estado.
- Separe lógica reutilizável em composables e mantenha estado derivado declarativo com os recursos reativos do Vue.
- Use Vue Router para navegação e Pinia para estado compartilhado quando a funcionalidade exigir. Mantenha estado local no componente quando suficiente.

Exemplo de contrato e função pura:

```ts
export interface ExamSummary {
  id: string
  hasResult: boolean
}

export function countCompletedExams(exams: readonly ExamSummary[]): number {
  return exams.filter((exam) => exam.hasResult).length
}
```

## Componentes e estilos

- Use Headless UI, Element Plus e Tailwind CSS conforme a responsabilidade: primitivas acessíveis, componentes prontos e composição visual por utilitários, respectivamente. Selecione o recurso adequado a cada caso, sem duplicar uma mesma interação entre bibliotecas.
- Adicione dependências somente quando necessárias à tarefa e após examinar as existentes. A lista de tecnologias deste guia não é uma ordem para instalar todas antecipadamente.
- Implemente responsividade com Tailwind em abordagem mobile-first. Alinhe tokens e breakpoints ao `DESIGN.md`, em vez de presumir que os padrões do framework correspondem ao projeto.
- Preserve semântica, navegação por teclado, foco visível e rótulos acessíveis ao integrar ou personalizar componentes.

## Desempenho

- Reutilize funções do VueUse quando atenderem à necessidade e simplificarem reatividade ou gestão de recursos. Evite adicionar a biblioteca para substituir uma operação trivial.
- Use carregamento dinâmico para componentes não críticos e importações dinâmicas nas rotas apropriadas.
- Envolva componentes com dependências assíncronas compatíveis em `<Suspense>` com uma interface de fallback útil. Para componentes carregados por `defineAsyncComponent`, verifique a integração com Suspense; a importação dinâmica de uma rota, isoladamente, não ativa seu fallback.
- Prefira imagens WebP, informe dimensões e preserve a proporção para reservar espaço no layout. Use carregamento preguiçoso nas imagens fora da área inicial; carregue prontamente imagens críticas para o LCP.
- Aproveite code splitting no build do Vite. Inspecione o resultado do build antes de definir divisão manual de chunks; justifique a estratégia por tamanho, carregamento e cache, evitando fragmentação arbitrária.
- Avalie carregamento, estabilidade visual e resposta às interações com Lighthouse ou WebPageTest. Considere LCP, CLS e a referência a FID do prompt de origem; use também as métricas de interação disponíveis na versão da ferramenta, registrando seus nomes e o que foi efetivamente medido.
- Fundamente otimizações nos resultados obtidos. Registre página ou fluxo, ferramenta, condições da medição e limitações; não declare melhoria sem evidência comparável.

## Critérios de conclusão

Antes de encerrar uma tarefa de implementação ou revisão do front:

- Confirme que os arquivos respeitam o escopo do front, TypeScript, Composition API e as convenções de organização e nomes.
- Confirme que a interface segue o `DESIGN.md` e verifique responsividade e acessibilidade nas interações alteradas.
- Execute os scripts pertinentes já existentes para tipos, lint, testes e build. Consulte a configuração real para descobrir os comandos; relate quando um script ou ambiente não estiver disponível.
- Para mudanças com impacto em carregamento ou renderização, examine os chunks, as imagens e as medições de desempenho pertinentes.
- Informe os arquivos alterados, as verificações realizadas e seus resultados. Identifique explicitamente itens não verificados e regras não aplicáveis à tarefa, sem apresentar suposições como validações.

Em tarefas exclusivamente documentais, valide conteúdo, links e coerência entre instruções; verificações de execução da aplicação só são necessárias se houver alteração executável.
