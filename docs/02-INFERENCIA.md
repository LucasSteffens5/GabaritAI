# Leitura de fotografias

## Peso inicial

O arquivo `weights-selected/weights-selected.pt` é montado em `/weights/weights.pt`, somente para leitura. O código de treino em `mlops/train.py` declara a ordem das quatro classes e o checkpoint tem 133.723.439 bytes. O arquivo não tem nomes de classe preenchidos nos metadados observados.

| ID retornado pelo detector | Nome da classe | Uso |
|---:|---|---|
| 1 | `option_marked` | Alternativa marcada |
| 2 | `option_unmarked` | Alternativa sem marca |
| 3 | `question_block` | Bloco da questão |
| 4 | `question_number` | Região do número |

Essa correspondência segue a ordem de classes no treino e foi conferida em uma imagem real. O checkpoint carregou sem chaves incompatíveis com `RFDETRSmall`, quatro classes, quatro camadas no decoder e resolução 704. O detector usa limiar preliminar de 0,15 para reter candidatos. O limite para aceitar uma resposta é configurável por `GABARITAI_AUTOMATION_THRESHOLD` e usa 0,70 por padrão. Esse limite é experimental.

## Fluxo atual

1. Validar assinatura do conteúdo, formato, tamanho e megapixels com Pillow.
2. Calcular brilho médio e nitidez aproximada com OpenCV. Recusar valores extremos, com opção de aprovação manual registrada.
3. Abrir e corrigir a orientação EXIF para inferência, sem editar a foto original.
4. Chamar `RFDETRSmall` com o peso fornecido em CPU.
5. Recortar as caixas `question_number` ou, se o detector não localizar o número, a região de cabeçalho do bloco. Ampliar e executar Tesseract para reconhecer dígitos.
6. Associar caixa de número, bloco e alternativas por contenção espacial.
7. Ordenar alternativas em leitura por linha e posição horizontal.
8. Criar sugestão para uma marca única quando número, quantidade de alternativas e confiança forem suficientes.
9. Encaminhar número ausente, caixa incompleta, marca múltipla, branco e leitura incerta para revisão.

## Invariantes

- A chave correta do gabarito não é passada ao leitor.
- Questão ausente não desloca respostas subsequentes.
- Resposta em branco nunca é inferida automaticamente.
- Marcas múltiplas nunca são resolvidas por intensidade.
- Sugestão, caixas e confiança são mantidas para consulta.
- O resultado de inferência não será apresentado como probabilidade validada.

## Checklist de verificação do checkpoint

- [x] Confirmar compatibilidade da arquitetura com `rfdetr==1.13.2`.
- [x] Carregar peso em um container sem GPU.
- [x] Conferir OCR dos números 67 e 70 em uma fotografia real.
- [x] Conferir a marcação da questão 70 e encaminhar a questão 67 para revisão por baixa confiança.
- [ ] Medir tempo e memória de cada foto.
- [ ] Visualizar classes e caixas em imagens anotadas da base v4.
- [ ] Conferir associação em duas colunas e formatos de alternativa diferentes.

## Limitações atuais

O carregamento em CPU e a leitura de uma foto estão confirmados. A questão 70 foi aceita automaticamente; a questão 67 da mesma foto ficou em revisão por confiança baixa. Isso demonstra o fluxo, não a precisão geral. A ordem das alternativas assume leitura por linhas. Foto com grade ou alinhamento ambíguo ainda precisa de inspeção cuidadosa pelo professor.
