FROM python:3.13-slim-bookworm

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
COPY requirements.txt .
RUN python -m pip install --no-cache-dir --only-binary=:all: -r requirements.txt && python -m pip check
COPY alembic.ini .
COPY alembic alembic
COPY app app
RUN groupadd --system krikbuzz && useradd --system --gid krikbuzz krikbuzz
USER krikbuzz

CMD ["python", "-m", "uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--ws", "wsproto", "--ws-max-size", "4096", "--limit-concurrency", "384", "--timeout-graceful-shutdown", "15", "--no-server-header"]
