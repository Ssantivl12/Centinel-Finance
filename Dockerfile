FROM node:22-bookworm-slim AS web
WORKDIR /app
COPY package.json package-lock.json ./
COPY apps/simulador-web/package.json apps/simulador-web/
RUN npm ci --no-audit --no-fund
COPY apps/simulador-web/ apps/simulador-web/
RUN npm run build:simulador

FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY simulacion_operativa/ simulacion_operativa/
COPY agentes_simulacion/ agentes_simulacion/
COPY --from=web /app/apps/simulador-web/dist/ web/
USER 10001:10001
EXPOSE 8010
HEALTHCHECK --interval=15s --timeout=5s --start-period=10s CMD ["python", "-c", "from urllib.request import urlopen; urlopen('http://127.0.0.1:8010/', timeout=3).close()"]
CMD ["python", "-m", "simulacion_operativa.servidor", "--host", "0.0.0.0", "--web", "web"]
