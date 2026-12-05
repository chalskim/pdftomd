# syntax=docker/dockerfile:1

# ---------- 1) 프론트엔드 빌드 ----------
FROM node:20-slim AS frontend
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# ---------- 2) 백엔드 + 런타임 ----------
FROM python:3.12-slim
WORKDIR /app

# Tesseract OCR 엔진 + 한국어/영어/OSD 언어팩(시스템 tessdata 사용)
RUN apt-get update && apt-get install -y --no-install-recommends \
        tesseract-ocr \
        tesseract-ocr-eng \
        tesseract-ocr-kor \
        tesseract-ocr-osd \
        libgl1 \
        libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

COPY backend/requirements.txt ./backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt

COPY backend/ ./backend/
COPY --from=frontend /app/frontend/dist ./frontend/dist

RUN mkdir -p backend/uploads && chmod -R 777 backend/uploads

ENV PYTHONUNBUFFERED=1
WORKDIR /app/backend
EXPOSE 7860
# Render 는 PORT 환경변수, HF Spaces 는 기본 7860
CMD ["sh", "-c", "uvicorn main:app --host 0.0.0.0 --port ${PORT:-7860}"]
