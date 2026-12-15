# Aceite da demonstração

## Preparação

- [x] Docker Desktop ativo e engine Linux acessível.
- [x] `weights-selected/weights-selected.pt` presente no diretório do projeto.
- [x] Imagem construída com sucesso e frontend alcançável em `http://localhost:8002`.
- [x] `/api/health` confirma que o leitor está disponível.
- [x] Foto de demonstração é uma fotografia real de uma página da base v4.

## Roteiro de uso

1. [x] Criar prova e gabarito de demonstração para a questão 70.
2. [x] Publicar o gabarito e confirmar que edição ficou bloqueada.
3. [x] Enviar uma foto real com identificador `DEMO-70`.
4. [x] Iniciar o lote e consultar o resultado por HTTP.
5. [x] Verificar no ensaio histórico que a resposta D passou automaticamente com confiança acima de 85%.
6. [x] Confirmar que a nota foi calculada como 10,00 e que os resultados são persistidos após reiniciar o container.
7. [x] Verificar em teste unitário que uma confiança menor que 85% exigia revisão no ensaio histórico.
8. [x] Confirmar o limite configurável de 70%, incluindo 70%, 69,99%, 84%, condições ambíguas e configurações alternativas.
9. [x] Resolver uma pendência visualmente pela interface e confirmar nota no espelho individual.
10. [x] Enviar uma foto recusada, aprová-la pela linha do lote e confirmar que entrou na fila.

## Critérios

- Nenhuma resposta programada ou amostra simulada.
- A classe e o número de cada questão estão vinculados à foto real correta.
- Nota corresponde ao cálculo publicado.
- Pendências não apresentam nota provisória.
- Foto substituída não permite decisão de versão anterior.
- [x] Testes unitários aprovados.
- [x] Interface revisada manualmente em computador, incluindo revisão e espelho.
- [ ] Interface revisada manualmente em tela móvel.
- MLOps e o arquivo de peso original permanecem intocados.

## Situação atual

Fluxo validado em uma foto de base v4 sob o limite histórico de 85%. A questão 70 foi lida como D com confiança de marca de 85,57%, aprovada automaticamente, e recebeu nota 10,00. A questão 67 ficou abaixo do limite, foi encaminhada para revisão pela interface e confirmada como B pelo professor. O espelho identificou uma decisão automática e uma humana; a decisão e a nota permaneceram após reiniciar o container. Isso demonstra o fluxo, não mede a taxa de acerto geral do modelo. A revisão visual em celular ainda precisa de validação manual.

Aprovação manual de foto recusada foi conferida na tela Fotos: a ação aparece com o motivo visível, abre a confirmação com prévia e justificativa e encaminha a foto aprovada para correção.

## Comparação dos registros locais

Na consulta do volume local em 15/12/2026, havia 29 respostas registradas em 11 envios com respostas. 19 estavam automáticas com o limite de 85%, e 5 envios estavam totalmente automáticos. Nenhuma resposta observada tinha confiança entre 70% e 85%, então a projeção com 70% permaneceu em 19 respostas automáticas e 5 envios totalmente automáticos. Entre as 19 respostas automáticas, 15 coincidiram com os gabaritos cadastrados e 4 divergiram. Essa amostra não demonstra aumento de cobertura e não estima a precisão geral do leitor. As respostas abaixo de 70% ou sem vínculo continuam dependendo de revisão.
