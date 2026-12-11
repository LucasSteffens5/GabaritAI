# Numeração impressa, vínculo de região e cobertura

## Modelo e contratos

- `exam_questions.question_number` continua sendo o identificador interno sequencial.
- `printed_number` é inteiro positivo, único por prova, default compatível com `question_number` e editável somente em rascunhos.
- Inferência recebe `question_number` interno, `printed_number` e quantidade de alternativas. Gabarito não é enviado ao serviço de inferência.
- Resultados incluem número impresso detectado, região da questão em coordenadas normalizadas, questões vinculadas e questões ausentes. Associação não única é registrada como pendente.

## Regras de cobertura

- Cada caixa de questão é associada pelo número impresso reconhecido em CPU; páginas com duas colunas são válidas e sobreposição vertical entre colunas não invalida o conjunto.
- Processar todas as questões com uma única região compatível, ainda que outras caixas estejam ausentes. Caixas duplicadas, sem número legível ou fora da prova não deslocam respostas.
- Persistir a região e a cobertura por revisão da imagem para a interface consultar e corrigir vínculos.
- Se faltar qualquer questão configurada, manter a submissão sem nota e sem decisão para ausentes. A substituição completa incrementa a revisão e descarta resultados vinculados à imagem antiga.

## Migração e compatibilidade

- Backfill dos números impressos existentes usa os números internos atualmente exibidos.
- Compatibilidade de inferência mantém clientes antigos com `printed_number` ausente usando `question_number` como default.
- OpenAPI e tipos TypeScript acompanham os novos campos.

## Critérios de aceite

1. Números impressos positivos e sem duplicatas são validados no serviço e no banco.
2. Imagens históricas conservam a numeração que exibiam.
3. Questões de duas colunas numeradas 27–30 são vinculadas por número, não por ordenação vertical.
4. Fotos parciais localizam questões disponíveis sem publicar nota e mostram quais faltam.
5. Substituir a imagem invalida leituras da revisão anterior.
