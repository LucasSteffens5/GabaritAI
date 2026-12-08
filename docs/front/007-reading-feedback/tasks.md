# Tarefas — FRONT-007

- [x] **T001 — Explicitar falha e confirmação da sugestão**
  - Mostrar estados diferentes para leitura sem sugestão e hipótese aguardando confirmação.
- [x] **T002 — Apresentar origem, OCR e motivo**
  - Diferenciar YOLO, análise da imagem, OCR executado e dados históricos ausentes.
- [x] **T003 — Traduzir falhas e proteger mensagens técnicas**
  - Centralizar mensagens em português para falhas de API, upload, processamento e detecção; adaptar motivos históricos e usar contexto seguro para mensagens desconhecidas ou técnicas.
- [x] **T004 — Validar acessibilidade e estados de revisão**
  - Compose: Vitest **67 passed**, typecheck, ESLint e build Vite aprovados. Testes cobrem erro de rede, timeout, cancelamento, resposta JSON inválida, erros HTTP conhecidos/desconhecidos, códigos de qualidade conhecidos/desconhecidos e motivo técnico de detecção oculto na revisão e no espelho.
