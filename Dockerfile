FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    APP_ENV=production \
    STORAGE_DIR=/app/outputs

WORKDIR /app

COPY pyproject.toml uv.lock README.md content_calendar.md ./
COPY src ./src
COPY agents ./agents
COPY briefs ./briefs
COPY examples ./examples
COPY crew.jsonc eval.jsonc ./

RUN pip install --no-cache-dir -e ".[api]" \
    && useradd --create-home --shell /usr/sbin/nologin appuser \
    && mkdir -p /app/outputs \
    && chown -R appuser:appuser /app

USER appuser
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.environ.get('PORT', '8000') + '/health', timeout=3)" || exit 1

CMD ["sh", "-c", "python -m marketing_crew.demo_seed && exec uvicorn marketing_crew.api:create_starlette_app --factory --host 0.0.0.0 --port ${PORT:-8000}"]
