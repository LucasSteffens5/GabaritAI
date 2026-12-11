# Backend

Documente nesta área serviços, regras de negócio, persistência, segurança e integrações. Para cada funcionalidade, crie uma pasta numerada e copie os [modelos de spec](_templates/spec.md) e de [tasks](_templates/tasks.md).

## Índice

| ID | Funcionalidade | Status | Documentação |
| --- | --- | --- | --- |
| 001 | Fundação, Banco de Dados e Arquitetura Base | concluída | [Spec](001-foundation/spec.md) · [Tarefas](001-foundation/tasks.md) |
| 002 | Gestão de Provas e Construtor de Gabarito | concluída | [Spec](002-exam-management/spec.md) · [Tarefas](002-exam-management/tasks.md) |
| 003 | Upload em Lote e Quality Gate de Imagens | concluída | [Spec](003-batch-upload-quality-gate/spec.md) · [Tarefas](003-batch-upload-quality-gate/tasks.md) |
| 004 | Implementação inicial de Correção e Revisão Manual | substituída por 007 | [Spec](004-grading-review/spec.md) · [Tarefas](004-grading-review/tasks.md) |
| 005 | Painel de Resultados e Espelho de Correção por Aluno | concluída | [Spec](005-exam-results/spec.md) · [Tarefas](005-exam-results/tasks.md) |
| 006 | Quality gate real no upload de fotos | em revisão de aceitação | [Spec](006-real-image-quality-gate/spec.md) · [Tarefas](006-real-image-quality-gate/tasks.md) |
| 007 | Servir pesos YOLO26 e processar notas oficiais | concluída | [Spec](007-production-yolo-grading/spec.md) · [Tarefas](007-production-yolo-grading/tasks.md) |
| 008 | Proveniência e motivos da leitura automática | em implementação | [Spec](008-image-reading-provenance/spec.md) · [Tarefas](008-image-reading-provenance/tasks.md) |
| 009 | Aprovação manual de fotos recusadas | concluída | [Spec](009-manual-quality-override/spec.md) · [Tarefas](009-manual-quality-override/tasks.md) |
| 010 | Numeração impressa, vínculo de região e cobertura | concluída | [Spec](010-printed-question-links/spec.md) · [Tarefas](010-printed-question-links/tasks.md) |

Adicione uma linha por funcionalidade. Exemplo de formato: `001 | Nome da funcionalidade | rascunho | 001-nome/spec.md`. Os exemplos dos modelos são ilustrativos e não representam demandas aprovadas.
