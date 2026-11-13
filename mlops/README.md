# MLOps · Pipeline YOLO11 para OMR

O código reutilizável fica neste diretório. Treinos, inferência de modelo, exportação e experimentos são executados no Google Colab. Dados reais, cópias de auditoria, pesos e checkpoints ficam no Drive privado e não devem ser adicionados ao Git.

## Colab

1. Abra [yolo11_omr_pipeline.ipynb](notebooks/yolo11_omr_pipeline.ipynb) no Google Colab.
2. Após o merge do pipeline, defina CODE_REF com o SHA completo do commit publicado. O notebook verifica que o checkout corresponde ao SHA.
3. Se o repositório for privado, configure um segredo do Colab chamado GITHUB_TOKEN com permissão de leitura.
4. Selecione Python 3, GPU G4, RAM alta e runtime mais recente. A célula de preflight registra GPU, CUDA e versões. Para treino, o dispositivo padrão é 0. Para validação e inferência de sanidade, escolha cpu na célula correspondente.
5. Salve data.yaml, dataset_manifest.json, imagens e rótulos autorizados em MyDrive/GabaritAI-OMR/dataset. Ajuste RUN_ID para identificar a execução.
6. Rode primeiro os testes sintéticos e revise as imagens de exemplo. Rode baseline e candidato com os mesmos dados. Após revisar val, preencha e congele os gates no notebook antes de executar test.

O ensaio sintético opcional treina yolo11n.pt por uma época, grava checkpoints em uma pasta separada e executa uma avaliação curta em CPU. Ele verifica o runtime e a sanidade da inferência, sem avaliar a qualidade do detector. O treino real é iniciado em células próprias.

## Contrato do dataset

data.yaml declara path, names na ordem option, question, question_options, response e opcionalmente train, val e test. Quando os três splits são omitidos, o validador os cria por grupos com seed 42 e proporção-alvo 70/15/15. Splits parciais são rejeitados. Quando os três são fornecidos, devem cobrir cada imagem exatamente uma vez, incluir as quatro classes por split e manter os grupos isolados.

O manifesto é JSON e informa versão, origem, licença ou autorização, critérios de anotação e os registros de imagem. Exemplo:

    {
      "dataset_version": "omr-v1",
      "source": "Origem autorizada",
      "license": "Termos ou autorização de uso",
      "annotation_rules": "Critérios versionados de anotação",
      "images": [
        {
          "path": "images/prova-001/pagina-01.jpg",
          "exam_id": "prova-001",
          "sheet_id": "folha-01",
          "capture_session_id": "sessao-01",
          "related_paths": [],
          "negative": false
        }
      ]
    }

Os rótulos correspondem aos caminhos de imagem sob images/, substituindo esse segmento por labels/ e usando .txt. Cada linha é class_id x_center y_center width height normalizada. Rótulos vazios exigem negative: true. O validador também agrupa imagens ligadas pelos identificadores, caminhos relacionados e hash de conteúdo.

## Comandos principais

O notebook chama o script de forma tipada e separa as fases. Faça auditoria antes do treino:

    python mlops/train_omr_yolo11.py validate --data /content/omr-dataset/data.yaml --manifest /content/omr-dataset/dataset_manifest.json --output-dir /content/drive/MyDrive/GabaritAI-OMR/runs/omr-001/audit

O treino usa o YAML preparado e os hashes da auditoria:

    python mlops/train_omr_yolo11.py train --data-yaml /content/drive/MyDrive/GabaritAI-OMR/runs/omr-001/audit/data.prepared.yaml --audit-report /content/drive/MyDrive/GabaritAI-OMR/runs/omr-001/audit/audit-report.json --dataset-sha256 HASH_DA_AUDITORIA --run-id omr-001-yolo11s --model yolo11s.pt --drive-runs-dir /content/drive/MyDrive/GabaritAI-OMR/runs --local-runs-dir /content/omr-runs

Para retomar, repita o comando com os mesmos argumentos e acrescente --resume. A retomada valida hash do checkpoint, hash do dataset e hash da configuração. Cada época salva um snapshot de last.pt e best.pt no Drive; um treino concluído deve ser avaliado a partir de best.pt.

## Artefatos e aceite

Cada execução guarda auditoria, manifestos de split, prévias, métricas, configuração congelada e evidências de paridade. freeze registra os gates aprovados em val; evaluate --split test exige esse arquivo e não acessa o teste antes do congelamento. A publicação requer avaliação aprovada, paridade PyTorch/ONNX, medição CPU e revisão documentada da licença aplicável. Os arquivos best.pt, best.onnx e model_metadata.json são gravados no diretório privado de release.

Para rodar os testes sintéticos sem treinar, use python -m pytest -q mlops/tests em CI ou Colab, instalando mlops/requirements-test.txt. Não instale runtimes de Python no host de desenvolvimento para executar este pipeline.
