FROM pytorch/pytorch:2.9.1-cuda12.8-cudnn9-runtime@sha256:7b324d212a4450795b49edba9949b7cdc72429148a64e974334bfe5774d51385

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    YOLO_CONFIG_DIR=/runs/.ultralytics

WORKDIR /opt/gabaritai
COPY mlops/pipeline/requirements-runtime.txt /opt/gabaritai/requirements-runtime.txt
COPY mlops/inference/requirements.txt /opt/gabaritai/inference-requirements.txt
RUN apt-get update \
    && apt-get install -y --no-install-recommends libxcb1 libgl1 libglib2.0-0 libsm6 libxext6 libxrender1 \
    && rm -rf /var/lib/apt/lists/* \
    && python -m pip install --no-cache-dir paddlepaddle==3.2.0 --index-url https://www.paddlepaddle.org.cn/packages/stable/cpu/ --extra-index-url https://pypi.org/simple \
    && python -m pip install --no-cache-dir -r /opt/gabaritai/requirements-runtime.txt \
    && python -m pip install --no-cache-dir -r /opt/gabaritai/inference-requirements.txt \
    && python -m pip install --no-cache-dir fastapi==0.128.5 python-multipart==0.0.20 'uvicorn[standard]==0.40.0'
COPY mlops/inference/download_ocr_model.py /opt/gabaritai/download_ocr_model.py
RUN python /opt/gabaritai/download_ocr_model.py
COPY mlops/pipeline/gabaritai_ml /opt/gabaritai/gabaritai_ml
