# Documentação

As especificações e tarefas do projeto ficam organizadas por área:

- [Front](front/README.md): interface e experiência do usuário.
- [Backend](backend/README.md): serviços, regras de negócio e integrações.
- [MLOps](mlops/README.md): dados, treinamento, avaliação e operação de modelos.

## Como documentar uma funcionalidade

1. Escolha a área responsável e consulte seu índice.
2. Crie uma pasta com o próximo número daquela área e um nome curto em kebab-case, por exemplo `001-login`.
3. Copie os arquivos `spec.md` e `tasks.md` de `_templates/` para a pasta da funcionalidade.
4. Preencha primeiro a especificação. Use identificadores `REQ-001` para requisitos e `AC-001` para critérios de aceite. Os identificadores são únicos dentro da especificação e permanecem estáveis enquanto houver referências a eles.
5. Registre em `tasks.md` tarefas `T001`, vinculando cada uma aos requisitos ou critérios que atende. Os identificadores de tarefa são únicos dentro daquele arquivo.
6. Adicione uma linha ao índice da área, com identificador, título, status e link para a pasta.

Cada área mantém sua própria numeração. Para uma entrega que atravessa áreas, cada área documenta sua parte e a especificação de origem referencia as demais com links relativos. Por exemplo, de `front/001-login/spec.md` para `backend/001-autenticacao/spec.md`, use `../../backend/001-autenticacao/spec.md`. Defina cada requisito na área responsável por implementá-lo.

## Status

Use na especificação um destes status: `rascunho`, `em-revisao`, `aprovada` ou `concluida`. O índice da área deve refletir o status atual da especificação.

Para tarefas, use `pendente`, `em-andamento`, `bloqueada` ou `concluida`. Marque uma tarefa como concluída somente depois de registrar o resultado e como ele foi verificado.

## Modelos

Cada área mantém modelos próprios com exemplos ilustrativos:

- [Modelo de spec do Front](front/_templates/spec.md) e [modelo de tasks do Front](front/_templates/tasks.md).
- [Modelo de spec do Backend](backend/_templates/spec.md) e [modelo de tasks do Backend](backend/_templates/tasks.md).
- [Modelo de spec de MLOps](mlops/_templates/spec.md) e [modelo de tasks de MLOps](mlops/_templates/tasks.md).
