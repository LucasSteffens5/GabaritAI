FROM ghcr.io/astral-sh/uv:0.8.15 AS uv
FROM python:3.12.11-slim-bookworm

COPY --from=uv /uv /uvx /bin/
ENV UV_PROJECT_ENVIRONMENT=/opt/venv UV_LINK_MODE=copy PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /workspace
COPY pyproject.toml uv.lock* ./
RUN uv sync --locked --no-install-project --group dev
COPY . .
RUN uv sync --locked --group dev
EXPOSE 8000
