"""PDF → Markdown 변환 웹 서비스 백엔드 (FastAPI)."""

import io
import json
import os
import threading
import time
import uuid
import zipfile
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from converter import available_ocr_langs, convert_pdf_to_markdown

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
UPLOAD_DIR = os.path.join(BASE_DIR, "uploads")
FRONTEND_DIST = os.path.join(BASE_DIR, "..", "frontend", "dist")
os.makedirs(UPLOAD_DIR, exist_ok=True)

app = FastAPI(title="PDF to Markdown")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

_executor = ThreadPoolExecutor(max_workers=3)
_lock = threading.Lock()
_jobs: dict[str, dict] = {}


def _json_path(job_id):
    return os.path.join(UPLOAD_DIR, f"{job_id}.json")


def _persist(job):
    """작업 메타데이터 + 변환 결과를 디스크에 저장(재시작 후에도 유지)."""
    data = {k: v for k, v in job.items() if k != "path"}
    tmp = _json_path(job["id"]) + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(tmp, _json_path(job["id"]))
    except OSError:
        pass


def _remove_files(job):
    for p in (job.get("path"), _json_path(job["id"])):
        if p:
            try:
                os.remove(p)
            except OSError:
                pass


def _load_all():
    """디스크에 저장된 작업을 메모리로 로드하고, 미완료 작업은 재처리한다."""
    requeue = []
    for fn in sorted(os.listdir(UPLOAD_DIR)):
        if not fn.endswith(".json"):
            continue
        try:
            with open(os.path.join(UPLOAD_DIR, fn), encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        jid = data.get("id")
        pdf = os.path.join(UPLOAD_DIR, f"{jid}.pdf")
        if not jid or not os.path.isfile(pdf):
            continue
        data["path"] = pdf
        if data.get("status") not in ("done", "error"):
            data["status"] = "queued"
            data["progress"] = 0
            requeue.append(jid)
        _jobs[jid] = data
    for jid in requeue:
        _executor.submit(_process, jid)


def _recover_orphans():
    """영속 데이터가 없는 원본 PDF(이전 버전 업로드)를 찾아 복구·재변환한다."""
    known = {fn[:-5] for fn in os.listdir(UPLOAD_DIR) if fn.endswith(".json")}
    for fn in sorted(os.listdir(UPLOAD_DIR)):
        if not fn.endswith(".pdf"):
            continue
        stem = fn[:-4]
        jid = stem.split("_")[0] if "_" in stem else stem
        if jid in _jobs or jid in known:
            continue
        src = os.path.join(UPLOAD_DIR, fn)
        dest = os.path.join(UPLOAD_DIR, f"{jid}.pdf")
        try:
            if src != dest:
                os.replace(src, dest)
        except OSError:
            continue
        original = stem[len(jid) + 1 :] if "_" in stem else stem
        if not original.lower().endswith(".pdf"):
            original += ".pdf"
        now = time.time()
        job = {
            "id": jid,
            "filename": original,
            "size": os.path.getsize(dest),
            "path": dest,
            "status": "queued",
            "progress": 0,
            "markdown": "",
            "warnings": [],
            "stats": {},
            "error": None,
            "ocrLang": "kor",
            "ocrMode": "auto",
            "createdAt": now,
            "updatedAt": now,
        }
        _jobs[jid] = job
        _executor.submit(_process, jid)


@app.on_event("startup")
def _on_startup():
    _load_all()
    _recover_orphans()


def _public(job, detail=False):
    base = {
        "id": job["id"],
        "filename": job["filename"],
        "size": job["size"],
        "status": job["status"],
        "progress": job["progress"],
        "ocrPages": job.get("stats", {}).get("ocrPages", 0),
        "tables": job.get("stats", {}).get("tables", 0),
        "pages": job.get("stats", {}).get("pages", 0),
        "warningCount": len(job.get("warnings", [])),
        "createdAt": job["createdAt"],
        "updatedAt": job["updatedAt"],
        "error": job.get("error"),
    }
    if detail:
        base["markdown"] = job.get("markdown", "")
        base["warnings"] = job.get("warnings", [])
        base["stats"] = job.get("stats", {})
    return base


def _process(job_id):
    with _lock:
        job = _jobs.get(job_id)
        if not job:
            return
        job["status"] = "processing"
        job["updatedAt"] = time.time()
        path = job["path"]

    def on_progress(current, total):
        with _lock:
            if job_id in _jobs:
                _jobs[job_id]["progress"] = round(current / total * 100) if total else 0
                _jobs[job_id]["updatedAt"] = time.time()

    try:
        result = convert_pdf_to_markdown(
            path, ocr_lang=job["ocrLang"], ocr_mode=job["ocrMode"], progress_cb=on_progress
        )
    except Exception as exc:  # noqa: BLE001
        result = {"markdown": "", "warnings": [], "stats": {}, "error": str(exc)}

    with _lock:
        job = _jobs.get(job_id)
        if not job:
            return
        job["markdown"] = result.get("markdown", "")
        job["warnings"] = result.get("warnings", [])
        job["stats"] = result.get("stats", {})
        job["error"] = result.get("error")
        job["status"] = "error" if result.get("error") else "done"
        job["progress"] = 100
        job["updatedAt"] = time.time()
        _persist(job)


def _safe_name(name):
    return os.path.basename(name).replace("/", "_") or "document.pdf"


@app.get("/api/health")
def health():
    return {"ok": True, "ocrLangs": available_ocr_langs()}


@app.get("/api/ocr-langs")
def ocr_langs():
    return {"langs": available_ocr_langs()}


@app.post("/api/jobs")
async def create_jobs(
    files: list[UploadFile] = File(...),
    ocrLang: str = Form("kor+eng"),
    ocrMode: str = Form("auto"),
):
    created = []
    for f in files:
        safe = _safe_name(f.filename or "document.pdf")
        if not safe.lower().endswith(".pdf"):
            continue
        job_id = uuid.uuid4().hex[:12]
        dest = os.path.join(UPLOAD_DIR, f"{job_id}.pdf")
        content = await f.read()
        with open(dest, "wb") as out:
            out.write(content)
        now = time.time()
        job = {
            "id": job_id,
            "filename": safe,
            "size": len(content),
            "path": dest,
            "status": "queued",
            "progress": 0,
            "markdown": "",
            "warnings": [],
            "stats": {},
            "error": None,
            "ocrLang": ocrLang,
            "ocrMode": ocrMode,
            "createdAt": now,
            "updatedAt": now,
        }
        with _lock:
            _jobs[job_id] = job
            _persist(job)
        _executor.submit(_process, job_id)
        created.append(_public(job))
    if not created:
        raise HTTPException(status_code=400, detail="업로드된 PDF 파일이 없습니다.")
    return {"jobs": created}


@app.get("/api/jobs")
def list_jobs():
    with _lock:
        jobs = [_public(j) for j in _jobs.values()]
    jobs.sort(key=lambda j: j["createdAt"], reverse=True)
    return {"jobs": jobs}


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str):
    with _lock:
        job = _jobs.get(job_id)
        if not job:
            raise HTTPException(status_code=404, detail="작업을 찾을 수 없습니다.")
        return _public(job, detail=True)


@app.get("/api/jobs/{job_id}/markdown")
def get_markdown(job_id: str):
    with _lock:
        job = _jobs.get(job_id)
        if not job:
            raise HTTPException(status_code=404, detail="작업을 찾을 수 없습니다.")
        md = job.get("markdown", "")
    return Response(content=md, media_type="text/markdown; charset=utf-8")


def _content_disposition(filename):
    """한글 등 비-ASCII 파일명을 안전하게 전달(RFC 5987)."""
    fallback = filename.encode("ascii", "ignore").decode("ascii").strip() or "download.md"
    return f"attachment; filename=\"{fallback}\"; filename*=UTF-8''{quote(filename)}"


@app.get("/api/jobs/{job_id}/download")
def download(job_id: str):
    with _lock:
        job = _jobs.get(job_id)
        if not job:
            raise HTTPException(status_code=404, detail="작업을 찾을 수 없습니다.")
        md = job.get("markdown", "")
        name = os.path.splitext(job["filename"])[0] + ".md"
    return Response(
        content=md,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": _content_disposition(name)},
    )


class BatchBody(BaseModel):
    ids: list[str]


@app.post("/api/jobs/download")
def download_batch(body: BatchBody):
    buf = io.BytesIO()
    used = set()
    count = 0
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        with _lock:
            jobs = [_jobs[i] for i in body.ids if i in _jobs]
        for job in jobs:
            name = os.path.splitext(job["filename"])[0] + ".md"
            base = name
            n = 1
            while name in used:
                name = f"{os.path.splitext(base)[0]}_{n}.md"
                n += 1
            used.add(name)
            zf.writestr(name, job.get("markdown", ""))
            count += 1
    if count == 0:
        raise HTTPException(status_code=400, detail="다운로드할 작업이 없습니다.")
    buf.seek(0)
    return Response(
        content=buf.read(),
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="pdftomd_markdown.zip"'},
    )


@app.post("/api/jobs/delete")
def delete_batch(body: BatchBody):
    removed = 0
    with _lock:
        for jid in body.ids:
            job = _jobs.pop(jid, None)
            if job:
                removed += 1
                _remove_files(job)
    return {"removed": removed}


@app.delete("/api/jobs/{job_id}")
def delete_job(job_id: str):
    with _lock:
        job = _jobs.pop(job_id, None)
    if not job:
        raise HTTPException(status_code=404, detail="작업을 찾을 수 없습니다.")
    _remove_files(job)
    return {"removed": 1}


# 프로덕션 빌드가 있으면 정적 파일로 서빙 (SPA 폴백 포함)
if os.path.isdir(FRONTEND_DIST):
    _assets = os.path.join(FRONTEND_DIST, "assets")
    if os.path.isdir(_assets):
        app.mount("/assets", StaticFiles(directory=_assets), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str):
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not found")
        candidate = os.path.join(FRONTEND_DIST, full_path)
        if full_path and os.path.isfile(candidate):
            return FileResponse(candidate)
        return FileResponse(
            os.path.join(FRONTEND_DIST, "index.html"),
            headers={"Cache-Control": "no-cache"},
        )
