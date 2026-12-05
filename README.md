---
title: PDF to Markdown Studio
emoji: 📄
colorFrom: gray
colorTo: red
sdk: docker
app_port: 7860
pinned: false
---

# PDF → Markdown 변환 스튜디오

PDF를 Markdown으로 변환하는 웹 앱입니다. 스캔 문서 OCR(한국어/영어),
표(table) 추출을 지원합니다.

- 백엔드: FastAPI + PyMuPDF / pdfplumber / Tesseract OCR
- 프론트엔드: React + Vite (빌드 결과를 백엔드가 정적 서빙)

## 구성

- `frontend/` : React 앱. 빌드 시 `frontend/dist` 생성
- `backend/` : FastAPI 서버. `main.py`가 API와 `frontend/dist` 정적 파일을 함께 서빙
- `backend/tessdata/` : Tesseract 언어 데이터(kor/eng)

## 로컬 실행

```bash
# 프론트엔드 빌드
cd frontend && npm install && npm run build

# 백엔드 실행 (tesseract-ocr 필요)
cd ../backend && pip install -r requirements.txt
uvicorn main:app --host 0.0.0.0 --port 8000
```

## Docker

```bash
docker build -t pdftomd .
docker run -p 7860:7860 pdftomd
```
