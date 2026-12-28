# EVAC-GRID 单容器 Cloud Run 生产镜像（托管 FastAPI + Google ADK + 静态前端）
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/backend \
    PORT=8080

WORKDIR /app

COPY backend/requirements.txt /app/backend/requirements.txt
RUN pip install --no-cache-dir -r /app/backend/requirements.txt

COPY backend/app /app/backend/app
COPY frontend /app/frontend

# 使用非 root 用户运行容器，符合云原生安全最佳实践
RUN useradd -m -u 10001 evac && chown -R evac:evac /app
USER evac

WORKDIR /app/backend
EXPOSE 8080

CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080}"]
