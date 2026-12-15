FROM nvidia/cuda:12.6.3-cudnn-runtime-ubuntu22.04

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    MPLBACKEND=Agg \
    HF_HOME=/root/.cache/huggingface

RUN apt-get update && apt-get install -y --no-install-recommends \
      python3.10 python3-pip python3.10-dev git libglib2.0-0 libgl1 libgomp1 \
    && ln -sf /usr/bin/python3.10 /usr/local/bin/python \
    && ln -sf /usr/bin/pip3 /usr/local/bin/pip \
    && rm -rf /var/lib/apt/lists/*

RUN python -m pip install --upgrade pip==25.1.1 \
    && python -m pip install --index-url https://download.pytorch.org/whl/cu126 \
       torch==2.7.1 torchvision==0.22.1 \
    && python -m pip install \
       "rfdetr[train,augment]==1.13.2" \
       "albumentations==2.0.8" \
       "matplotlib==3.10.3" \
       "pycocotools==2.0.11" \
       "opencv-python-headless==4.11.0.86" \
       "Pillow==11.2.1"

# Triton's CUDA utilities compile a tiny helper module on first use.
RUN apt-get update && apt-get install -y --no-install-recommends build-essential \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /workspace
COPY train.py /workspace/train.py

CMD ["python", "train.py", "--mode", "validate", "--epochs", "10"]
