# The relay API of spec 003 (Cloud Run). The agent itself runs on Agent Runtime.
FROM python:3.13-slim
WORKDIR /app
RUN pip install --no-cache-dir uv
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev
COPY expense ./expense
COPY web ./web
USER 1000
CMD ["/app/.venv/bin/python", "-m", "web.main"]
