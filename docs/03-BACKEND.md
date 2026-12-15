# Backend e regras de negócio

## Estrutura

- `app/domain/grading.py` calcula notas e avalia condições de aceitação automática.
- `app/domain/results.py` compõe o resultado por questão sem alterar dados de leitura.
- `app/domain/reading.py` converte detecções ordenadas em candidato ou revisão.
- `app/domain/uploads.py` valida formato, limite e dimensões da imagem.
- `app/inference/reader.py` isola RF-DETR e OCR.
- `app/main.py` expõe a API, mantém o trabalhador sequencial e salva as decisões.
- `app/database.py` e `app/models.py` definem SQLite e entidades.

## Entidades persistidas

`Exam`, `Question`, `Batch` e `Submission`. Leituras, dados de imagem, razões de qualidade, aprovações e respostas são JSON no envio. Cada envio tem UUID próprio e `image_version` crescente.

## Regras implementadas

- Rascunho contém uma posição por questão. Publicar exige uma resposta válida para cada posição.
- Números impressos precisam ser positivos e exclusivos dentro da prova.
- Publicação bloqueia edição do gabarito.
- Cada lote aceita até 20 imagens JPEG/PNG, 10 MiB por imagem, 25 megapixels e 50 MiB somados.
- Fotos válidas do lote permanecem aproveitáveis quando um arquivo individual é inválido.
- A aprovação de qualidade só aceita envios recusados sem aprovação anterior, confere a versão da foto e registra responsável, justificativa, data e motivos originais antes de colocar o envio na fila.
- A fila aceita itens por lote e os processa sequencialmente. Ao iniciar, trabalhos interrompidos voltam à fila.
- Substituição limpa as leituras antigas e incrementa a versão da foto. Falha na validação mantém a imagem anterior.
- Revisão de vínculo ocorre antes das decisões de resposta.
- Confirmações humanas e automáticas ficam na origem da resposta.
- Nota só é calculada quando todas as questões têm decisão final.
- Cálculo usa escala 0–10 e duas casas com `ROUND_HALF_UP`.

## Estados

`aguardando`, `na_fila`, `processando`, `revisao_vinculos`, `revisao_respostas`, `corrigido`, `recusado` e `falha`.

## Cálculo

`10 × acertos ÷ total`. Letra errada, `BRANCO` e `ANULADA` valem zero. A prova anulada permanece no total. Pendência não recebe nota.

## Checklist

- [x] Criar e editar rascunho em uma única gravação do conjunto.
- [x] Validar publicação e bloquear edição depois dela.
- [x] Validar conteúdo e limites de fotos.
- [x] Persistir fila e reprocessar trabalho interrompido.
- [x] Gravar vínculo e decisão humana com versão da foto.
- [x] Calcular e devolver nota no espelho.
- [x] Executar testes unitários de domínio.
- [x] Verificar persistência real após reinício do container.
- [x] Registrar aprovação manual e encaminhar foto recusada para a fila.

## Limitações

Não há autenticação, concorrência multiusuário, migrações versionadas nem exclusão automática do banco. A correção é local e a inicialização cria o esquema SQLite atual. Testes de integração com SQLite não fazem parte da suíte solicitada, limitada a testes unitários.
