"""PDF -> Markdown 변환 엔진.

- 일반 텍스트 PDF: PyMuPDF 로 문단/제목/리스트 추출, pdfplumber 로 표 추출
- 스캔(이미지) PDF: 페이지를 렌더링한 뒤 Tesseract OCR 로 텍스트 인식
"""

import io
import os
import re
import time
from collections import Counter

import pymupdf
import pdfplumber
import pytesseract
from PIL import Image

# 로컬 tessdata(kor/eng 포함)가 있으면 우선 사용, 없으면 시스템 tessdata 사용
_TESSDATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tessdata")
_HAS_LOCAL_TESSDATA = os.path.isdir(_TESSDATA_DIR)
if _HAS_LOCAL_TESSDATA:
    os.environ.setdefault("TESSDATA_PREFIX", _TESSDATA_DIR)

BOLD_FLAG = 1 << 4  # PyMuPDF span flags: 4번째 비트 = bold

BULLET_RE = re.compile(r"^\s*[\u2022\u2023\u25CF\u25AA\u25E6\u2043\u2219\u00B7\u25A0\-\*]\s+")
ORDERED_RE = re.compile(r"^\s*(\d{1,3}|[a-zA-Z])[.)]\s+")

# 표 안의 텍스트를 문단으로 중복 출력하지 않기 위한 여유값(포인트)
_TABLE_PAD = 2.0


def available_ocr_langs():
    """설치된 OCR 언어 목록을 반환."""
    import subprocess

    try:
        env = dict(os.environ)
        if _HAS_LOCAL_TESSDATA:
            env["TESSDATA_PREFIX"] = _TESSDATA_DIR
        out = subprocess.run(
            ["tesseract", "--list-langs"],
            capture_output=True,
            text=True,
            env=env,
            timeout=10,
        ).stdout
    except Exception:
        return ["eng"]
    langs = []
    for line in out.splitlines()[1:]:
        line = line.strip()
        if line and not line.startswith("List of"):
            langs.append(line)
    return langs or ["eng"]


def _join_line_texts(texts):
    """한 블록 내 줄들을 하나의 문단으로 합친다. CJK 는 공백 없이 이어붙인다."""
    out = ""
    for t in texts:
        t = t.strip()
        if not t:
            continue
        if not out:
            out = t
        elif _is_cjk(out[-1]) or _is_cjk(t[0]):
            out += t
        elif out.endswith("-"):
            out = out[:-1] + t
        else:
            out += " " + t
    return out


def _is_cjk(ch):
    code = ord(ch)
    return (
        0x4E00 <= code <= 0x9FFF
        or 0x3040 <= code <= 0x30FF
        or 0xAC00 <= code <= 0xD7A3
    )


def _extract_blocks(page):
    """페이지의 텍스트 블록(문단) 목록을 추출."""
    data = page.get_text("dict")
    blocks = []
    for b in data.get("blocks", []):
        if b.get("type") != 0:
            continue
        line_texts = []
        sizes = []
        bold_chars = 0
        total_chars = 0
        for line in b.get("lines", []):
            spans = line.get("spans", [])
            text = "".join(s.get("text", "") for s in spans)
            if not text.strip():
                continue
            line_texts.append(text.strip())
            for s in spans:
                if not s.get("text", "").strip():
                    continue
                sizes.append(s.get("size", 0))
                total_chars += len(s["text"])
                if s.get("flags", 0) & BOLD_FLAG:
                    bold_chars += len(s["text"])
        if not line_texts:
            continue
        text = _join_line_texts(line_texts)
        if not text:
            continue
        x0, y0, x1, y1 = b["bbox"]
        blocks.append(
            {
                "text": text,
                "bbox": (x0, y0, x1, y1),
                "size": max(sizes) if sizes else 0.0,
                "bold_ratio": (bold_chars / total_chars) if total_chars else 0.0,
            }
        )
    return blocks


def _extract_tables(plumber_page):
    """pdfplumber 로 표를 추출하고 Markdown 렌더링용 rows 로 정리."""
    tables = []
    try:
        found = plumber_page.find_tables()
    except Exception:
        return tables
    for t in found:
        try:
            data = t.extract()
        except Exception:
            continue
        rows = []
        for row in data:
            cells = [("" if c is None else str(c)).replace("\n", " ").strip() for c in row]
            if any(cells):
                rows.append(cells)
        if len(rows) < 2:
            continue
        tables.append({"bbox": t.bbox, "rows": rows})
    return tables


def _rows_to_markdown(rows):
    ncol = max(len(r) for r in rows)
    rows = [r + [""] * (ncol - len(r)) for r in rows]

    def esc(c):
        return c.replace("|", "\\|")

    header = rows[0]
    body = rows[1:]
    lines = [
        "| " + " | ".join(esc(c) for c in header) + " |",
        "| " + " | ".join(["---"] * ncol) + " |",
    ]
    for r in body:
        lines.append("| " + " | ".join(esc(c) for c in r) + " |")
    return "\n".join(lines)


def _in_table(bbox, table_bbox):
    cx = (bbox[0] + bbox[2]) / 2.0
    cy = (bbox[1] + bbox[3]) / 2.0
    x0, y0, x1, y1 = table_bbox
    return (x0 - _TABLE_PAD) <= cx <= (x1 + _TABLE_PAD) and (
        y0 - _TABLE_PAD
    ) <= cy <= (y1 + _TABLE_PAD)


def _heading_level(size, body_size):
    if body_size <= 0 or size <= 0:
        return 0
    ratio = size / body_size
    if ratio >= 1.7:
        return 1
    if ratio >= 1.4:
        return 2
    if ratio >= 1.18:
        return 3
    return 0


def _render_block(block, body_size):
    text = block["text"]
    # 글자 크기 기반 제목 판별을 최우선 (숫자로 시작하는 제목 보호)
    level = _heading_level(block["size"], body_size)
    if level and len(text) <= 120:
        return "#" * level + " " + text
    if BULLET_RE.match(text):
        return "- " + BULLET_RE.sub("", text, count=1).strip()
    if ORDERED_RE.match(text):
        return ORDERED_RE.sub(lambda m: m.group(1) + ". ", text, count=1).strip()
    if block["bold_ratio"] >= 0.8 and len(text) <= 80:
        return "**" + text + "**"
    return text


def _is_list_line(line):
    return bool(BULLET_RE.match(line) or ORDERED_RE.match(line))


def _join_page_lines(lines):
    """문단 사이는 빈 줄로, 연속 리스트 항목 사이는 한 줄로 연결."""
    out = ""
    for ln in lines:
        if not out:
            out = ln
        elif _is_list_line(ln) and _is_list_line(out.split("\n")[-1]):
            out += "\n" + ln
        else:
            out += "\n\n" + ln
    return out


def _compute_body_size(doc, sample_pages=10):
    counter = Counter()
    for i in range(min(doc.page_count, sample_pages)):
        for block in _extract_blocks(doc[i]):
            size = round(block["size"], 1)
            counter[size] += len(block["text"])
    if not counter:
        return 0.0
    return counter.most_common(1)[0][0]


def _is_scanned_page(page, blocks, threshold=40):
    text_len = sum(len(b["text"]) for b in blocks)
    if text_len >= threshold:
        return False
    try:
        has_image = len(page.get_images(full=True)) > 0
    except Exception:
        has_image = False
    return has_image


def _ocr_page(page, lang):
    # psm 6: 단일 텍스트 블록으로 가정 → 문서 페이지에서 psm 3(자동)보다 정확
    dpi = 300
    pix = page.get_pixmap(dpi=dpi)
    img = Image.open(io.BytesIO(pix.tobytes("png")))
    text = pytesseract.image_to_string(img, lang=lang, config="--psm 6")
    return text.strip()


def _ocr_text_to_markdown(text):
    lines = [ln.strip() for ln in text.splitlines()]
    out = []
    for ln in lines:
        if not ln:
            continue
        if BULLET_RE.match(ln):
            out.append("- " + BULLET_RE.sub("", ln, count=1).strip())
        else:
            out.append(ln)
    return out


def convert_pdf_to_markdown(pdf_path, ocr_lang="kor+eng", ocr_mode="auto", progress_cb=None):
    """PDF 파일을 Markdown 으로 변환.

    ocr_mode: auto(스캔 페이지만 OCR) | always(모든 페이지 OCR) | off(OCR 안 함)
    반환: {markdown, warnings[], stats{}, error}
    """
    start = time.time()
    warnings = []
    stats = {"pages": 0, "ocrPages": 0, "tables": 0, "chars": 0, "seconds": 0.0}

    try:
        doc = pymupdf.open(pdf_path)
    except Exception as exc:  # noqa: BLE001
        return {"markdown": "", "warnings": [], "stats": stats, "error": f"PDF 열기 실패: {exc}"}

    if doc.needs_pass:
        doc.close()
        return {
            "markdown": "",
            "warnings": [],
            "stats": stats,
            "error": "암호로 보호된 PDF 는 지원하지 않습니다.",
        }

    stats["pages"] = doc.page_count
    body_size = _compute_body_size(doc)

    # 표 추출용 pdfplumber (실패해도 텍스트 변환은 계속)
    plumber = None
    try:
        plumber = pdfplumber.open(pdf_path)
    except Exception:  # noqa: BLE001
        warnings.append("표 추출 도구를 초기화하지 못했습니다. 텍스트만 변환했습니다.")

    md_parts = []
    local_langs = available_ocr_langs()
    use_lang = ocr_lang if ocr_lang in local_langs or set(ocr_lang.split("+")) <= set(
        local_langs
    ) else "eng"

    try:
        for i in range(doc.page_count):
            page = doc[i]
            blocks = _extract_blocks(page)

            ocr_this_page = ocr_mode == "always" or (
                ocr_mode == "auto" and _is_scanned_page(page, blocks)
            )

            if ocr_this_page:
                try:
                    text = _ocr_page(page, use_lang)
                except Exception as exc:  # noqa: BLE001
                    warnings.append(f"{i + 1}페이지 OCR 실패: {exc}")
                    text = ""
                stats["ocrPages"] += 1
                page_md = _ocr_text_to_markdown(text)
                if page_md:
                    md_parts.append("\n\n".join(page_md))
                if progress_cb:
                    progress_cb(i + 1, doc.page_count)
                continue

            # 일반 텍스트 페이지: 표 + 문단 결합
            tables = []
            if plumber is not None and i < len(plumber.pages):
                tables = _extract_tables(plumber.pages[i])

            elements = []
            for block in blocks:
                if any(_in_table(block["bbox"], t["bbox"]) for t in tables):
                    continue
                elements.append(
                    {"kind": "block", "y": block["bbox"][1], "block": block}
                )

            for t in tables:
                consumed = [
                    b["bbox"][1]
                    for b in blocks
                    if _in_table(b["bbox"], t["bbox"])
                ]
                y = min(consumed) if consumed else t["bbox"][1]
                elements.append({"kind": "table", "y": y, "table": t})

            elements.sort(key=lambda e: e["y"])

            page_lines = []
            for el in elements:
                if el["kind"] == "table":
                    page_lines.append(_rows_to_markdown(el["table"]["rows"]))
                    stats["tables"] += 1
                else:
                    page_lines.append(_render_block(el["block"], body_size))

            if page_lines:
                md_parts.append(_join_page_lines(page_lines))

            if progress_cb:
                progress_cb(i + 1, doc.page_count)
    finally:
        if plumber is not None:
            try:
                plumber.close()
            except Exception:  # noqa: BLE001
                pass
        doc.close()

    markdown = "\n\n".join(p for p in md_parts if p.strip()).strip() + "\n"
    stats["chars"] = len(markdown)

    if stats["ocrPages"]:
        warnings.append(
            f"{stats['ocrPages']}개 페이지를 스캔 이미지로 판별해 OCR 로 인식했습니다. "
            "인식 오류가 있을 수 있습니다."
        )
    if stats["tables"]:
        warnings.append(f"표 {stats['tables']}개를 Markdown 표로 변환했습니다.")
    if not markdown.strip():
        warnings.append("텍스트를 추출하지 못했습니다. 빈 문서이거나 지원하지 않는 형식일 수 있습니다.")

    stats["seconds"] = round(time.time() - start, 2)
    return {"markdown": markdown, "warnings": warnings, "stats": stats, "error": None}
