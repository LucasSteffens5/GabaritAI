# TDD e testes unitários

Os testes ficam em seams públicos de domínio. Não há teste de integração, navegador ou inferência automatizada real. O checkpoint será verificado manualmente com imagens locais.

## Interfaces sob teste

| Interface | Verifica | Não verifica |
|---|---|---|
| `calculate_grade` e `is_automatic_answer` | Arredondamento, faixas e condições independentes | Banco ou precisão do modelo |
| `assess_question` | Associação ao número, conjunto completo, única marca e revisão | Ordem geométrica extraída de foto |
| `optionLetters` e `validStudentId` | Opções exibidas e identificador limpo | Componentes no navegador real |

## Casos planejados

- [x] Notas 2/3, 1/16, 1/4, zero e 10/10 usam arredondamento esperado.
- [x] Limite configurado é inclusivo quando todas as outras condições são verdadeiras.
- [x] Limite padrão de 70%, confiança de 84% aprovada e valor abaixo de 70% revisado.
- [x] Configurações alternativas de 60%, 75% e 85% e valores inválidos cobertos.
- [x] `/api/health` publica o mesmo limite carregado pelo backend.
- [x] Interface formata o limite dinâmico sem arredondar configurações fracionárias.
- [x] Uma dúvida força revisão, mesmo com confiança alta.
- [x] Terceira posição vira C sem consultar o gabarito.
- [x] Questão ausente cria vínculo pendente sem deslocar outra resposta.
- [x] Marca múltipla exige decisão humana.
- [x] Confiança abaixo de 70% exige revisão e conjunto incompleto não vira candidato.
- [x] Gabarito rejeita números impressos repetidos.
- [x] Redução de alternativas remove resposta que deixou de existir.
- [x] Resposta final inclui acerto/erro sem modificar a leitura original.
- [x] Mensagem de confirmação avisa que a decisão humana é definitiva.
- [x] Só foto recusada pode ser aprovada, com justificativa válida e versão atual.
- [x] A ação de aprovação aparece somente para foto recusada.
- [x] Frontend expõe apenas as letras cadastradas.
- [x] Identificador com espaços externos é aceito após `trim`.
- [ ] Adicionar caso para empate de detecções.
- [x] Executar os testes dentro das imagens de dependências do projeto.

## Ciclo

Para cada regra nova, manter o ciclo teste que falha, implementação mínima, teste verde e próxima regra. Executar somente `pytest backend/tests/unit` e `npm test --prefix frontend` como suítes unitárias. A validação executou 37 casos do Pytest e 8 do Vitest dentro de containers locais, sem suíte de integração, E2E ou testes automatizados contra o modelo real.
