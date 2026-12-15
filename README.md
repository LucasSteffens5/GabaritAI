# GabaritAI

Correção de provas de múltipla escolha a partir de uma fotografia, para uso local do professor.

O GabaritAI foi desenvolvido com o auxílio de ferramentas de inteligência artificial (IA), usadas principalmente na implementação do frontend e do backend da aplicação. O projeto também aplicou conceitos de design orientado por especificações (*Spec-Driven Design*, SDD) sem recorrer a um kit específico.

## Abrir o aplicativo

1. Instale e inicie o Docker Desktop no modo Linux.
2. Confirme que o arquivo `weights-selected/weights-selected.pt` está nesta pasta.
3. No PowerShell, abra esta pasta e execute:

   ```powershell
   docker compose up --build
   ```

4. Abra [http://localhost:8002](http://localhost:8002).
5. Crie uma prova, preencha e publique o gabarito. Na aba **Fotos**, envie uma foto JPEG ou PNG por aluno e clique em **Corrigir fotos aprovadas**.
6. Se uma foto for recusada, use **Aprovar mesmo assim** na linha do lote, informe responsável e justificativa, e confirme. A foto será encaminhada para análise.
7. Resolva as dúvidas na aba **Revisão**. As notas concluídas aparecem em **Resultados**.

As fotografias e provas ficam no volume Docker `gabaritai-demo_gabaritai_data`. Para parar o aplicativo, pressione `Ctrl+C`. Reinicie com `docker compose up`. Para apagar os dados do professor, remova o volume explicitamente com `docker compose down --volumes`.

Se a porta 8002 também estiver ocupada, escolha uma porta livre antes de iniciar:

```powershell
$env:GABARITAI_HTTP_PORT = '8003'
docker compose up --build
```

Nesse caso, abra `http://localhost:8003`.

## Sobre a leitura

O aplicativo usa o checkpoint RF-DETR fornecido e executa em CPU. O limite experimental de confiança para correção automática é 70%, não uma medida validada de precisão. A questão precisa estar ligada à numeração esperada, as alternativas precisam estar completas e a marca precisa ser única. Leitura incompleta ou ambígua pede revisão do professor.

Para alterar o limite, crie ou edite `.env` nesta pasta e defina `GABARITAI_AUTOMATION_THRESHOLD`, usando um valor entre `0.0` e `1.0`, como `0.75` para 75%. O padrão é `0.70`. Ao instalar esta versão sobre uma imagem antiga, reconstrua e recrie uma vez com `docker compose up -d --build app`. Depois, mudanças apenas no limite podem ser aplicadas com `docker compose up -d --force-recreate app`, sem reconstruir a imagem. O backend valida o valor ao iniciar e informa o limite ativo em `/api/health`.

Confira a disponibilidade do leitor em [http://localhost:8002/api/health](http://localhost:8002/api/health). A primeira construção do Docker precisa baixar as dependências. Depois disso, o aplicativo funciona localmente.

## Exemplos do conjunto de dados

Cada mosaico reúne seis imagens da exportação `base-v4-roboflow`. Todas as imagens selecionadas têm anotações das quatro classes: alternativa marcada (`option_marked`), alternativa não marcada (`option_unmarked`), bloco da questão (`question_block`) e número da questão (`question_number`).

### Treino

![Mosaico de seis páginas digitalizadas do conjunto de treino](docs/dataset/mosaico-train.jpg)

### Validação

![Mosaico de seis fotos de celular do conjunto de validação](docs/dataset/mosaico-valid.jpg)

### Teste

![Mosaico de seis fotos de celular do conjunto de teste](docs/dataset/mosaico-test.jpg)

## Documentação técnica

- [Roadmap e checklist](docs/00-ROADMAP.md)
- [Arquitetura](docs/01-ARQUITETURA.md)
- [Leitura de fotografias](docs/02-INFERENCIA.md)
- [Backend e API](docs/03-BACKEND.md)
- [Interface](docs/04-FRONTEND.md)
- [Testes unitários](docs/05-TDD.md)
- [Docker](docs/06-DOCKER.md)
- [Aceite da demonstração](docs/07-ACEITE.md)

## Limites conhecidos

O uso é local, em um único computador e para um professor. A seleção visual de trecho durante a revisão registra a região indicada e a resposta final é sempre escolhida pelo professor quando a leitura ficou pendente. O mapeamento de classes foi conferido contra o código do treino. No ensaio histórico com limite de 85%, uma fotografia real foi processada em CPU e uma resposta passou pelo limite. Isso comprova o fluxo demonstrável, não a precisão geral do leitor.

O volume local atual inclui duas provas demonstrativas, uma automática (`DEMO-70`) e uma com revisão humana (`DEMO-REV-67-70`), ambas com uma foto real. O volume também pode conter outros dados locais. `docker compose down --volumes` apaga provas e fotografias de todo o volume.
