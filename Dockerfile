# Railway-tauglicher Container für den DAA-Dubletten-Service.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

# uv aus dem offiziellen Image kopieren.
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

WORKDIR /app

# Abhängigkeiten zuerst (Layer-Caching). uv.lock falls vorhanden.
COPY pyproject.toml ./
COPY uv.lock* ./
RUN uv sync --no-dev --no-install-project

# App-Code.
COPY . .
RUN uv sync --no-dev

EXPOSE 8000
# Railway setzt $PORT. Migration beim Start (idempotent; interne DB nur im Railway-Netz).
CMD ["sh", "-c", "uv run alembic upgrade head && uv run uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
