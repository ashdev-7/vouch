FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 UV_PROJECT_ENVIRONMENT=/opt/venv PATH=/opt/venv/bin:$PATH
WORKDIR /srv

COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project --no-cache

COPY . .
RUN useradd --system --no-create-home praman && mkdir -p .cache && chown praman .cache
USER praman

EXPOSE 8000
# The app is added after session 1 (PRD 23). Until then the image builds but has nothing to serve.
CMD ["sh", "-c", "python scripts/migrate.py && exec uvicorn app.main:create_app --factory --host 0.0.0.0 --port ${PORT:-8000}"]
