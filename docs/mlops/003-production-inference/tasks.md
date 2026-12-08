# Tarefas — MLOPS-003

- [x] **T001 — Validar o contrato dos checkpoints selecionados**
  - Conferir hashes, estrutura de diretórios, classes e tamanhos de entrada.
  - **Resultado:** O healthcheck passou e o SHA256 dos arquivos montados corresponde ao par selecionado.
- [x] **T002 — Implementar inferência por etapa e associação segura**
  - Detectar questões, recortar, localizar opções/marcas e retornar hipóteses revisáveis.
  - **Resultado:** A leitura real retornou uma resposta por questão e manteve todas sujeitas a revisão.
- [x] **T003 — Empacotar serviço Compose privado**
  - Carregar checkpoints somente leitura, escolher GPU opcional ou CPU e configurar healthcheck.
  - **Resultado:** O serviço ficou saudável em CPU; a variante NVIDIA está em `compose.gpu.yaml`.
- [x] **T004 — Verificar inferência sintética e real em CPU**
  - Cobrir contratos e casos ambíguos com testes sintéticos.
  - Executar uma leitura real com os pesos selecionados e registrar somente hashes/resultado técnico.
  - **Resultado:** 5 testes sintéticos passaram e a amostra real processou 10 respostas incertas sem hipótese de alternativa.
- [x] **T005 — Ler a letra da alternativa com OCR em CPU**
  - Instalar PaddleOCR e PaddlePaddle CPU no serviço privado.
  - Baixar durante o build a revisão fixa `PaddlePaddle/latin_PP-OCRv5_mobile_rec` do Hugging Face.
  - Associar a detecção `response` à caixa da alternativa, recortar a faixa impressa da letra no início da opção e derivar a letra do texto reconhecido.
  - **Resultado:** O container final passou o smoke com OCR real em CPU: o recorte `B)` foi lido como `B` com confiança `0.9948` (mínimo configurado `0.85`). As 31 verificações MLOps passaram; Ruff passou. O endpoint ativo retorna os hashes do par YOLO e a revisão OCR, e marca ausente continua explicitamente incerta.
