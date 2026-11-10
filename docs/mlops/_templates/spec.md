# [Nome da funcionalidade]

- **ID:** MLOPS-001
- **Status:** rascunho
- **Responsável:** [pessoa ou equipe]
- **Última atualização:** [AAAA-MM-DD]
- **Relacionadas:** [specs de outras áreas ou `Nenhuma`]

## Objetivo

[Qual capacidade de dados ou operação de modelos será entregue?]

## Problema

[Descreva a limitação atual e seu impacto no ciclo de vida do modelo.]

## Escopo

- [Etapa do fluxo de dados ou modelo incluída.]

## Fora de escopo

- [Etapa relacionada que esta entrega não cobre.]

## Requisitos

- **REQ-001:** [Comportamento esperado do pipeline, avaliação ou operação, com condição mensurável quando aplicável.]

## Contratos e interfaces

[Registre entradas, saídas, formatos, versões, métricas, limites e gatilhos operacionais relevantes. Se não houver, escreva `Não se aplica`.]

## Critérios de aceite

- **AC-001:** [Cenário verificável com resultado esperado e métrica ou evidência, quando aplicável.]

## Dependências

- [Fonte de dados, infraestrutura, modelo ou decisão necessária, ou `Nenhuma`.]

## Dúvidas pendentes

- [Questão em aberto ou `Nenhuma`.]

## Exemplo ilustrativo — remover ao copiar

Exemplo de requisito: **REQ-001:** cada execução de avaliação registra a versão do conjunto de dados e do modelo junto com as métricas produzidas.

Exemplo de aceite: **AC-001:** dada uma execução concluída, quando seus resultados forem consultados, então será possível identificar as versões usadas e recuperar as métricas registradas.
