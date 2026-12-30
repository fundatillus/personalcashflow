FROM ghcr.io/astral-sh/uv:python3.14-trixie-slim

ENV UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1 PYTHONUNBUFFERED=1 PCF_DATA_DIR=/data
WORKDIR /app

COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev
ENV PATH="/app/.venv/bin:$PATH"

COPY . .
RUN PCF_SECRET_KEY=build-only python manage.py collectstatic --noinput \
    && useradd --system --uid 10001 app \
    && rm -rf /data && install -d -o app -m 700 /data

USER app
VOLUME /data
EXPOSE 8000
CMD ["sh", "-c", "python manage.py migrate --noinput && exec gunicorn config.wsgi --bind 0.0.0.0:8000 --workers 1 --threads 4"]
