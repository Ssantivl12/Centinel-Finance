FROM python:3.12-slim AS base

# LightGBM requiere el runtime OpenMP.
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*

FROM base AS dependencies
RUN pip install --no-cache-dir uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-cache

FROM base AS runner
WORKDIR /app
ENV PATH="/app/.venv/bin:$PATH"
COPY --from=dependencies /app/.venv ./.venv
COPY . .

EXPOSE 8000
CMD ["python", "-m", "uvicorn", "plataforma.app:app", "--host", "0.0.0.0", "--port", "8000"]
