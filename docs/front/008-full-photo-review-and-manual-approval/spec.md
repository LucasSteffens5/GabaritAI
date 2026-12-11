# Revisão da foto inteira e aprovação manual da triagem

## Contexto

Professores precisam conferir a folha inteira mesmo quando o detector não localiza as questões. A triagem automática pode recusar uma foto legível ou uma foto utilizável com algum defeito; nesses casos o professor decide se autoriza o processamento.

## Requisitos

- Abrir a imagem no modo **Ajustar foto inteira**, preservando a proporção original e mostrando as quatro bordas no enquadramento inicial.
- Permitir zoom, navegação por arraste, toque e setas do teclado. **Ajustar foto inteira** restaura o enquadramento. Quando houver coordenadas de uma questão, oferecer atalho para essa região.
- Não renderizar o nome do leitor OCR quando `ocr_was_run=false`. Para `true`, mostrar **OCR executado** e o leitor; para `false`, **OCR não executado**; para `null`, **Informação indisponível**.
- Explicar em português se a falha ocorreu ao localizar a questão, a marca ou a letra. Não exibir uma resposta sugerida quando não houver evidência suficiente.
- Na seção de fotos recusadas, permitir abrir a foto inteira, consultar cada motivo e solicitar **Aprovar mesmo assim**.
- A confirmação exige justificativa breve e nome do responsável. Após sucesso, indicar **Aprovada pelo professor**, mantendo visíveis os motivos originais da triagem.
- Uma aprovação autoriza apenas o processamento da foto. A revisão humana das respostas e a cobertura completa continuam necessárias antes da nota oficial.
- Em fotos incompletas, mostrar as questões encontradas e faltantes e oferecer substituição da imagem. Não permitir decisões para questões sem região vinculada.

## Estados e erros

- Upload e carregamento da imagem têm estados carregando, sucesso e erro, com ação de tentar novamente.
- Erros de arquivo alterado, foto já processada, rejeição ainda não avaliada ou conflito de substituição são comunicados em português e levam a lista à versão atual.
- Reenvio substitui a revisão anterior; decisões e inferências da imagem antiga não aparecem associadas à nova.

## Acessibilidade e responsividade

- Controles com rótulos acessíveis, foco visível, alvos de toque de pelo menos 44 × 44 px e operação por teclado.
- Desktop e celular permitem chegar aos quatro cantos da foto sem cortar o arquivo original.

## Critérios de aceite

1. A revisão inicial mostra a proporção e as quatro bordas da foto original em desktop e celular.
2. Zoom, pan, teclado, toque e ajuste à foto inteira funcionam; a região da questão pode ser reenquadrada quando disponível.
3. As três situações de OCR (executado, não executado, legado indisponível) são distintas e o leitor só aparece quando executado.
4. A lista de recusadas permite inspecionar a foto e confirmar aprovação com responsável e justificativa; o estado aprovado fica explícito.
5. A confirmação não publica nota; a correção continua na fila normal e depende das respostas e da cobertura completa.
