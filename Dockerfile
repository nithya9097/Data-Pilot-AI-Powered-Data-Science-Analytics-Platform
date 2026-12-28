FROM node:22-bookworm-slim AS frontend
WORKDIR /src/frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DATAPILOT_HOME=/data
WORKDIR /app
COPY backend/requirements.txt ./backend/
RUN pip install --no-cache-dir -r backend/requirements.txt
COPY backend/mlflow.txt ./backend/
ARG INSTALL_MLFLOW=false
RUN if [ "$INSTALL_MLFLOW" = "true" ]; then pip install --no-cache-dir -r backend/mlflow.txt; fi
COPY backend/ ./backend/
COPY data/sample/retail_orders.csv ./data/sample/retail_orders.csv
COPY --from=frontend /src/frontend/public ./frontend/public
COPY --from=frontend /src/frontend/dist ./frontend/dist
RUN useradd --create-home --uid 10001 app && mkdir -p /data && chown app:app /data
USER app
EXPOSE 8000
CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]