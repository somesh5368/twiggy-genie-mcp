FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY backend/requirements.txt ./backend/requirements.txt
RUN pip install --upgrade pip && pip install -r backend/requirements.txt

COPY data ./data
COPY backend/app ./backend/app

ENV DB_PATH=/app/data/twiggy_genie.db \
    DATA_DIR=/app/data

EXPOSE 8000

# FastAPI lifespan automatically creates tables and seeds 120 restaurants + 3,000 dishes.
CMD ["sh", "-c", "uvicorn backend.app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
