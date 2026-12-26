FROM node:22-alpine AS frontend
WORKDIR /app
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/index.html frontend/tsconfig.json frontend/vite.config.ts ./
COPY frontend/src src
RUN npm run build

FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never PATH=/app/.venv/bin:$PATH
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev
COPY backend backend
COPY streamlit_app streamlit_app
COPY scripts scripts
COPY data/eval_tickets.json data/benchmark_results.json data/
COPY data/eval data/eval
COPY --from=frontend /app/dist frontend/dist
# The database lives in the /data volume; /app/data only holds the labeled tickets and results.
RUN useradd --uid 1000 app && mkdir /data && chown -R app /data /app/data
USER app
ENV TICKETGRAPH_DB=/data/tickets.db
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=30s CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/api/health', timeout=4)"]
CMD ["uvicorn", "backend.api:app", "--host", "0.0.0.0", "--port", "8000", "--timeout-graceful-shutdown", "10"]
