FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /usr/local/bin/uv
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 UV_PROJECT_ENVIRONMENT=/opt/venv PATH=/opt/venv/bin:$PATH
WORKDIR /srv

COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project --no-cache

# ADempiere's files are fetched here, so that the site wakes up quickly. They are not in our repository.
COPY core/__init__.py core/sources.py core/
COPY scripts/__init__.py scripts/fetch_adempiere.py scripts/
RUN python scripts/fetch_adempiere.py

COPY . .
RUN useradd --system --no-create-home praman
USER praman

EXPOSE 8000
CMD ["sh", "scripts/start.sh"]
