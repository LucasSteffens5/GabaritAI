# Docker local

## Construção

O Dockerfile multi-stage monta a aplicação em um só container. O primeiro estágio compila React/Vite. O segundo usa Python 3.11, PyTorch CPU, RF-DETR, FastAPI e Tesseract com idiomas português e inglês.

O Compose publica a porta 8002 por padrão neste computador, pois já existem serviços locais usando 8000 e 8001. Monta o peso como somente leitura e persiste banco/fotos no volume `gabaritai-demo_gabaritai_data`. Não usa GPU nem serviço externo durante a execução. A porta pode ser trocada pela variável `GABARITAI_HTTP_PORT`. O limite experimental de correção automática usa `GABARITAI_AUTOMATION_THRESHOLD`, com padrão `0.70`.

## Comandos

```powershell
docker compose up --build
```

Para instalar esta versão sobre uma imagem anterior, reconstrua e recrie uma vez:

```powershell
docker compose up -d --build app
```

Depois, para mudar apenas o limite, defina `GABARITAI_AUTOMATION_THRESHOLD=0.75` em `.env` para usar 75%, por exemplo. Recrie o contêiner para aplicar a configuração, sem reconstruir a imagem:

```powershell
docker compose up -d --force-recreate app
```

O valor deve ficar entre `0.0` e `1.0`. O backend encerra a inicialização se a configuração for inválida. Consulte o valor ativo em `/api/health`.

Em outro terminal:

```powershell
docker compose ps
```

Para parar, `Ctrl+C`. Para remover os dados locais e o volume, execute `docker compose down --volumes` sabendo que provas e fotos também serão apagadas.

## Checklist

- [x] Criar imagem multi-stage do frontend e backend.
- [x] Fixar as versões principais de dependências.
- [x] Montar `weights-selected` somente para leitura.
- [x] Persistir banco e arquivos em volume nomeado.
- [x] Incluir Tesseract local sem dependência de API externa.
- [x] Construir a imagem com Docker Desktop.
- [x] Abrir `/api/health` e verificar estado do leitor.
- [x] Fazer upload, reiniciar e confirmar persistência.
- [x] Confirmar que a inferência usa CPU.

## Atenção

A primeira construção baixa e instala bibliotecas. Docker Desktop precisa estar iniciado com o engine Linux acessível. Peso e `mlops/` são excluídos do contexto de construção. O peso entra apenas pela montagem local de leitura.
