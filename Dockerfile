FROM ghcr.io/astral-sh/uv:python3.14-trixie-slim

ENV UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1 PYTHONUNBUFFERED=1 PCF_DATA_DIR=/data
WORKDIR /app

COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev
ENV PATH="/app/.venv/bin:$PATH"

COPY . .
# Source files can be private to their owner on the host; the app user must read them.
RUN PCF_SECRET_KEY=build-only python manage.py collectstatic --noinput \
    && find . -path ./.venv -prune -o -exec chmod a+rX {} + \
    && useradd --uid 10001 app \
    && rm -rf /data && install -d -o app -m 700 /data

USER app
VOLUME /data
EXPOSE 8000
CMD ["sh", "-c", "python manage.py migrate --noinput && exec gunicorn config.wsgi --bind 0.0.0.0:8000 --workers 1 --threads 4 --no-control-socket"]
