# Arquitetura da aplicação

## Componentes

- Frontend React, TypeScript, Vite, Tailwind CSS e Lucide Icons.
- Backend FastAPI com SQLAlchemy e SQLite.
- RF-DETR Small com PyTorch CPU, OpenCV, Pillow e Tesseract OCR local.
- Um processo assíncrono no backend processa fotos sequencialmente. O estado da fila fica em SQLite e fotos ficam em um volume Docker.
- O FastAPI entrega os arquivos compilados do frontend e a API na mesma origem, na porta 8000 dentro do container e 8002 na máquina hospedeira por padrão.

## Caminho dos dados

1. O professor salva e publica um gabarito imutável.
2. Uploads válidos viram envios associados a prova, lote e aluno.
3. O processamento verifica qualidade, carrega o modelo uma vez, detecta objetos e aplica OCR somente à caixa do número da questão.
4. A leitura guarda caixas, confiança, sugestão e justificativas sem consultar o gabarito.
5. Respostas confiáveis entram na correção. As demais são finalizadas pelo professor na tela de revisão.
6. Ao concluir todas as questões, a nota e o espelho ficam disponíveis.

## Persistência e recuperação

- `exams` e `questions` guardam provas e gabaritos.
- `batches` e `submissions` guardam lote, foto, estado, leituras e nota.
- Leituras e decisões ficam em colunas JSON; não há banco de vetores ou serviço remoto.
- A inicialização converte trabalhos interrompidos em itens da fila para nova tentativa.
- O volume `gabaritai-demo_gabaritai_data` guarda banco e fotos. O peso é montado em `/weights` somente para leitura.

## Interfaces públicas

A API usa JSON para prova, leitura e resultados. Upload usa multipart/form-data. Imagens usam `/media/{submission_id}`. Rotas principais:

| Grupo | Rotas |
|---|---|
| Provas | `GET/POST /api/exams`, `GET/PUT /api/exams/{id}`, `POST /api/exams/{id}/publish` |
| Lotes | `POST /api/exams/{id}/batches`, `GET /api/batches/{id}`, `POST /api/batches/{id}/process` |
| Revisão | `GET /api/exams/{id}/reviews`, `PUT /api/submissions/{id}/links`, `PUT /api/submissions/{id}/answers/{number}` |
| Resultado | `GET /api/exams/{id}/results`, `GET /api/submissions/{id}` |
| Foto | `PUT/DELETE /api/submissions/{id}/photo`, `POST /api/submissions/{id}/approve`, `POST /api/submissions/{id}/retry` |
| Estado | `GET /api/health` |

## Decisões conservadoras

- Respostas corretas entram no cálculo somente após a etapa de leitura.
- O limite experimental de correção automática é configurável pela variável `GABARITAI_AUTOMATION_THRESHOLD`, com padrão de 0,70. O valor não foi calibrado.
- Foto sem marca exige confirmação de branco.
- Respostas humanas e imagens têm versão para rejeitar decisões atrasadas após substituição.
- A infraestrutura é adequada à demonstração local. Não é um serviço multiusuário nem foi dimensionada para operação pública.

## Limitação observada

A leitura das alternativas ainda depende da ordem geométrica das caixas por linha, seguida de leitura da esquerda para a direita. Provas com diagramas mais complexos podem exigir revisão. A imagem da revisão permite selecionar e registrar a região da questão, depois o professor escolhe a resposta observada.
