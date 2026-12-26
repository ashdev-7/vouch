FROM python:3.12-slim-trixie
COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /usr/local/bin/uv
ENV PYTHONUNBUFFERED=1 UV_COMPILE_BYTECODE=1 UV_PROJECT_ENVIRONMENT=/opt/venv PATH=/opt/venv/bin:/usr/lib/postgresql/17/bin:$PATH
WORKDIR /srv

# A small PostgreSQL inside the image is the test database where there is no Oracle. It holds made-up rows only.
RUN mkdir -p /etc/postgresql-common && echo "create_main_cluster = false" > /etc/postgresql-common/createcluster.conf \
  && apt-get update && apt-get install -y --no-install-recommends postgresql-17 && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project --no-cache

# ADempiere's files are fetched here, so that the site wakes up quickly. They are not in our repository.
COPY core/__init__.py core/sources.py core/
COPY scripts/__init__.py scripts/fetch_adempiere.py scripts/
RUN python scripts/fetch_adempiere.py --postgres

COPY . .
# Compiled once here, because the free plan has only a tenth of a processor to do it at every start.
RUN python -m compileall -q ai app core evals github jobs oracle postgres scripts
RUN useradd --system --no-create-home vouch && mkdir -m 700 /var/lib/vouch && chown vouch /var/lib/vouch
USER vouch
RUN sh scripts/test_database.sh create

EXPOSE 8000
CMD ["sh", "scripts/start.sh"]
