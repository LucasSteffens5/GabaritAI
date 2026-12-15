FROM node:22-alpine AS frontend
WORKDIR /frontend
COPY frontend/package.json ./package.json
RUN npm install --no-audit --no-fund
COPY frontend/ ./
RUN npm test
RUN npm run build

FROM python:3.11-slim-bookworm AS app
ARG TARGETARCH
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    OMP_NUM_THREADS=2 \
    GABARITAI_DATA_DIR=/data \
    GABARITAI_WEIGHTS=/weights/weights.pt
RUN apt-get update && apt-get install -y --no-install-recommends \
      libgl1 libglib2.0-0 libgomp1 tesseract-ocr tesseract-ocr-por tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY backend/requirements.txt ./requirements.txt
RUN python -m pip install --upgrade pip==25.1.1 \
    && if [ "$TARGETARCH" = "arm64" ]; then \
         python -m pip install torch==2.7.1 torchvision==0.22.1; \
       else \
         python -m pip install --index-url https://download.pytorch.org/whl/cpu \
           torch==2.7.1+cpu torchvision==0.22.1+cpu; \
       fi \
    && python -m pip install -r requirements.txt
COPY backend/app ./app
COPY --from=frontend /frontend/dist ./static
RUN mkdir -p /data/images
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
