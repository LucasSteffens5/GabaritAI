# [Nome da funcionalidade]

- **ID:** BACKEND-001
- **Status:** rascunho
- **Responsável:** [pessoa ou equipe]
- **Última atualização:** [AAAA-MM-DD]
- **Relacionadas:** [specs de outras áreas ou `Nenhuma`]

## Objetivo

[Qual capacidade do sistema será entregue?]

## Problema

[Descreva a limitação ou necessidade que motiva a mudança.]

## Escopo

- [Regra, serviço ou integração incluída.]

## Fora de escopo

- [Item relacionado que esta entrega não cobre.]

## Requisitos

- **REQ-001:** [Regra de negócio ou comportamento do serviço, com condição e resultado esperado.]

## Contratos e interfaces

[Registre endpoints, eventos, formatos de entrada e saída, erros, autenticação e compatibilidade relevantes. Se não houver, escreva `Não se aplica`.]

## Critérios de aceite

- **AC-001:** [Condição verificável, incluindo resposta ou efeito esperado.]

## Dependências

- [Serviço, dado ou decisão necessária, ou `Nenhuma`.]

## Dúvidas pendentes

- [Questão em aberto ou `Nenhuma`.]

## Exemplo ilustrativo — remover ao copiar

Exemplo de requisito: **REQ-001:** ao consultar um recurso inexistente, o serviço retorna um erro de recurso não encontrado sem revelar dados de outros usuários.

Exemplo de aceite: **AC-001:** dada uma consulta por identificador inexistente, quando o endpoint for chamado por um usuário autenticado, então a resposta terá o código documentado de não encontrado e o formato de erro definido.
