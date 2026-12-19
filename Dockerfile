FROM python:3.13-slim AS runtime
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PATH="/app/.venv/bin:$PATH"
RUN pip install --no-cache-dir uv
COPY pyproject.toml uv.lock ./
COPY vendor ./vendor
RUN cd vendor && sha256sum -c SHA256SUMS
RUN --mount=type=cache,target=/root/.cache/uv UV_LINK_MODE=copy UV_HTTP_TIMEOUT=180 uv sync --frozen --no-dev --no-install-project
COPY src ./src
COPY alembic.ini ./
COPY migrations ./migrations
RUN --mount=type=cache,target=/root/.cache/uv UV_LINK_MODE=copy UV_HTTP_TIMEOUT=180 uv sync --frozen --no-dev
CMD ["uvicorn", "yafd_chat.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--no-access-log", "--ws", "wsproto", "--ws-max-size", "1048576"]

FROM runtime AS tests
RUN --mount=type=cache,target=/root/.cache/uv UV_LINK_MODE=copy UV_HTTP_TIMEOUT=180 uv sync --frozen
COPY tests ./tests

FROM runtime AS release
