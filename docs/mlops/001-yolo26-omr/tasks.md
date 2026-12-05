# Tarefas — MLOPS-001 YOLO26m

**Spec:** [spec.md](spec.md)

- [x] Manter o notebook autossuficiente de Colab com pesos YOLO26m e saídas de execuções anteriores removidas.
- [x] Registrar o contrato das cinco classes, os dois fluxos de treino e os limites de uso.
- [x] Validar a estrutura JSON e a sintaxe Python do notebook no CI.
- [ ] Abrir o notebook em uma sessão limpa do Colab e confirmar instalação, carregamento de `yolo26m.pt`, treino curto, validação e inferência em CPU.
- [ ] Executar a avaliação final no conjunto de teste e registrar métricas, versão das dependências, dataset/hash, hardware, tempos e limitações.
