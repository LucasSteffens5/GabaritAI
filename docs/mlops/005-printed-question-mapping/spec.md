# Leitura de folhas parciais e em duas colunas

## Entrada e saída

- Entrada por questão: identificador interno, número impresso e quantidade de alternativas. Não recebe gabarito.
- Saída por questão: sugestão ou motivo de revisão, origem da sugestão, se OCR rodou, número impresso associado e caixa da questão em coordenadas normalizadas.
- Saída geral: regiões de questão encontradas, números legíveis, associações únicas e questões ausentes.

## Inferência

1. O primeiro YOLO localiza regiões de questão. Caixa faltante não cancela a página.
2. Para cada região, OCR em CPU lê o número impresso. Só associa quando o número é compatível com exatamente uma questão cadastrada; sobreposição vertical entre colunas não é motivo de rejeição.
3. O segundo YOLO detecta opções e marcas dentro de cada região em resolução suficiente.
4. Associação de marca usa a posição da linha inicial da alternativa, sem confundir texto que continua em linhas seguintes.
5. OCR em CPU reconhece a letra. Se ela estiver coberta, usar posição apenas quando os demais rótulos formarem sequência completa e houver uma lacuna única coincidente com uma única marca. A análise local de tinta segue como fallback sujeito às mesmas verificações.
6. Foto cortada, caixa sem número, numeração duplicada/fora da prova, caixa de opção incompleta, nenhuma marca ou várias marcas permanecem sem sugestão e retornam motivo claro.

## Qualificação de liberação

- Avaliar CPU com separação por origem da prova; nenhuma foto da mesma prova pode atravessar calibração e teste reservado.
- Medir questões localizadas/vinculadas, marcações elegíveis cobertas, precisão de todas as sugestões, falsas sugestões, motivos de revisão e latência.
- Fotos descartadas no quality gate permanecem no denominador de operação. Sugestões em questão errada, questão sem marca ou com marcas ambíguas contam como erros.
- Liberar leitura automática somente com cobertura >=85% das marcações legíveis e precisão >=98% entre todas as sugestões. Se os pesos não alcançarem os limites, manter sugestões novas desabilitadas; revisão humana e funções de triagem continuam disponíveis.
- Pesos YOLO atuais não são alterados. Fotografias e anotações privadas ficam fora do Git.

## Critérios de aceite

1. Questões de uma ou duas colunas são processadas independentemente quando o número é lido sem ambiguidade.
2. Ausências locais não interrompem a leitura de outras questões, mas deixam a cobertura incompleta.
3. Numeração duplicada ou ilegível não desloca respostas nem gera sugestão.
4. Marcas múltiplas, ausência de marca, cortes ou rótulos ilegíveis resultam em revisão sem sugestão.
5. Resultado do holdout reservado e latência CPU determinam explicitamente se a rotina pode ser habilitada.
