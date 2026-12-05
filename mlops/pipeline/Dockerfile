FROM pytorch/pytorch:2.9.1-cuda12.8-cudnn9-runtime@sha256:7b324d212a4450795b49edba9949b7cdc72429148a64e974334bfe5774d51385

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    YOLO_CONFIG_DIR=/runs/.ultralytics

WORKDIR /opt/gabaritai
COPY . /opt/gabaritai/pipeline
RUN apt-get update \
    && apt-get install -y --no-install-recommends libxcb1 libgl1 libglib2.0-0 libsm6 libxext6 libxrender1 \
    && rm -rf /var/lib/apt/lists/* \
    && python -m pip install --no-cache-dir -r /opt/gabaritai/pipeline/requirements-runtime.txt \
    && python -m pip install --no-cache-dir --no-deps -e /opt/gabaritai/pipeline

ENTRYPOINT ["python", "-m", "gabaritai_ml"]
