import asyncio
import functools
import io
import math
import re
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Optional

import pymupdf
import pytesseract
from PIL import Image

from app.core.config import settings


class OCRTimeoutError(TimeoutError):
    """Raised when PDF text extraction / OCR exceeds the configured time budget."""


class PDFValidationError(ValueError):
    """Raised when a PDF violates structural or resource bounds."""


MIN_SAFE_OCR_DPI = 72
TARGET_OCR_DPI = 300

_ocr_executor: Optional[ThreadPoolExecutor] = None


def _get_ocr_executor() -> ThreadPoolExecutor:
    global _ocr_executor
    if _ocr_executor is None:
        _ocr_executor = ThreadPoolExecutor(
            max_workers=max(1, settings.OCR_MAX_WORKERS),
            thread_name_prefix="nfse-ocr",
        )
    return _ocr_executor


def _check_deadline(deadline: Optional[float]) -> Optional[float]:
    if deadline is None:
        return None
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise OCRTimeoutError("Processamento de OCR excedeu o tempo limite configurado.")
    return remaining


def _compute_safe_ocr_dpi(width_pt: float, height_pt: float, pixel_limit: int) -> int:
    width_in = max(width_pt / 72.0, 0.1)
    height_in = max(height_pt / 72.0, 0.1)
    max_safe_dpi = math.floor(math.sqrt(pixel_limit / (width_in * height_in)))
    if max_safe_dpi < MIN_SAFE_OCR_DPI:
        raise PDFValidationError("Página do PDF excede o limite seguro de pixels para OCR.")

    render_dpi = min(TARGET_OCR_DPI, max_safe_dpi)
    while render_dpi >= MIN_SAFE_OCR_DPI:
        projected_pixels = math.ceil(width_in * render_dpi) * math.ceil(height_in * render_dpi)
        if projected_pixels <= pixel_limit:
            return render_dpi
        render_dpi -= 1

    raise PDFValidationError("Página do PDF excede o limite seguro de pixels para OCR.")


def extract_text_from_pdf(
    pdf_path: str,
    *,
    max_pages: Optional[int] = None,
    max_image_pixels: Optional[int] = None,
    deadline: Optional[float] = None,
) -> str:
    page_limit = max_pages if max_pages is not None else settings.MAX_PDF_PAGES
    pixel_limit = max_image_pixels if max_image_pixels is not None else settings.MAX_PDF_IMAGE_PIXELS
    Image.MAX_IMAGE_PIXELS = pixel_limit

    with pymupdf.open(pdf_path) as doc:
        if doc.page_count <= 0:
            raise PDFValidationError("PDF inválido ou sem páginas.")
        if doc.page_count > page_limit:
            raise PDFValidationError(f"PDF excede o limite máximo de {page_limit} páginas.")

        raw_text_parts: list[str] = []
        for page in doc:
            _check_deadline(deadline)
            raw_text_parts.append(page.get_text())
        raw_text = "\n".join(raw_text_parts)

        # If native text is too small, treat as scanned PDF and run bounded OCR
        if len(raw_text.strip()) < 50:
            ocr_parts: list[str] = []
            for page in doc:
                remaining = _check_deadline(deadline)
                rect = page.rect
                render_dpi = _compute_safe_ocr_dpi(rect.width, rect.height, pixel_limit)

                pix = page.get_pixmap(dpi=render_dpi)
                if pix.width * pix.height > pixel_limit:
                    raise PDFValidationError("Página do PDF excede o limite seguro de pixels para OCR.")

                ocr_kwargs = {"lang": "por"}
                if remaining is not None:
                    ocr_kwargs["timeout"] = max(0.1, remaining)

                with Image.open(io.BytesIO(pix.tobytes("png"))) as img:
                    try:
                        ocr_parts.append(pytesseract.image_to_string(img, **ocr_kwargs))
                    except RuntimeError as exc:
                        if "timeout" in str(exc).lower():
                            raise OCRTimeoutError("Processamento de OCR excedeu o tempo limite configurado.") from exc
                        raise
            raw_text = "\n".join(ocr_parts)

        return raw_text


async def extract_text_from_pdf_bounded(
    pdf_path: str,
    *,
    timeout_seconds: Optional[float] = None,
) -> str:
    timeout = timeout_seconds if timeout_seconds is not None else settings.OCR_TIMEOUT_SECONDS
    deadline = time.monotonic() + timeout
    loop = asyncio.get_running_loop()
    executor = _get_ocr_executor()
    worker = functools.partial(extract_text_from_pdf, pdf_path, deadline=deadline)
    future = loop.run_in_executor(executor, worker)
    try:
        return await asyncio.wait_for(future, timeout=timeout + 0.5)
    except asyncio.TimeoutError as exc:
        raise OCRTimeoutError(f"Processamento de OCR excedeu o limite de {timeout}s.") from exc


def parse_nfs_e_data(raw_text: str) -> dict:
    data = {
        "invoice_number": None,
        "issuer_cnpj": None,
        "total_value": 0.0,
        "issue_date": None,
        "description": None,
        "raw_text": raw_text,
    }

    clean_text = raw_text or ""

    number_pattern_nfse = r"(?i)(?:n[uú]mero da nota|nota fiscal n[ºo°]|nfs-e n[ºo°])\s*:?\s*(\d+)"
    numbers_found = re.findall(number_pattern_nfse, clean_text)
    if numbers_found:
        data["invoice_number"] = numbers_found[0]
    else:
        danfe_number_pattern = r"\b(\d{9})\b"
        danfe_numbers = re.findall(danfe_number_pattern, clean_text)
        if danfe_numbers:
            data["invoice_number"] = danfe_numbers[0]

    cnpj_pattern = r"\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}"
    cnpjs_found = re.findall(cnpj_pattern, clean_text)
    if cnpjs_found:
        data["issuer_cnpj"] = cnpjs_found[0]

    value_pattern = r"\b(\d{1,3}(?:\.\d{3})*,\d{2})\b"
    values_found = re.findall(value_pattern, clean_text)
    if values_found:
        numeric_values = []
        for v in values_found:
            clean_v = v.replace(".", "").replace(",", ".")
            try:
                numeric_values.append(float(clean_v))
            except ValueError:
                pass
        if numeric_values:
            data["total_value"] = max(numeric_values)

    date_pattern = r"\b(\d{2}/\d{2}/\d{4})\b"
    dates_found = re.findall(date_pattern, clean_text)
    if dates_found:
        data["issue_date"] = dates_found[0]

    upper_text = clean_text.upper()
    if "NATUREZA DA OPERA" in upper_text:
        try:
            split_text = upper_text.split("NATUREZA DA OPERA")[1]
            lines = split_text.split("\n")
            desc = [line.strip() for line in lines if line.strip() and len(line.strip()) > 3]
            if desc:
                first_part = desc[0].replace("ÇÃO", "").strip()
                second_part = desc[1] if len(desc) > 1 else ""
                data["description"] = f"{first_part} {second_part}".strip()[:100]
        except Exception:
            pass
    elif "DESCRI" in upper_text:
        try:
            split_text = upper_text.split("DESCRI")[1]
            lines = split_text.split("\n")
            desc = [line.strip() for line in lines if line.strip() and len(line.strip()) > 3]
            if desc:
                first_part = desc[0].replace("ÇÃO DO SERVIÇO", "").replace("ÇÃO", "").strip()
                second_part = desc[1] if len(desc) > 1 else ""
                data["description"] = f"{first_part} {second_part}".strip()[:100]
        except Exception:
            pass

    return data
