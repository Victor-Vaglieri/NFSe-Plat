from pathlib import Path
from typing import Optional

import pymupdf
from fastapi import HTTPException, UploadFile, status

from app.core.config import settings

READ_CHUNK_BYTES = 64 * 1024

PDF_MAGIC = b"%PDF-"
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
JPEG_MAGIC = b"\xff\xd8\xff"

ALLOWED_OS_EXTENSIONS = {
    ".pdf": ("application/pdf", PDF_MAGIC),
    ".png": ("image/png", PNG_MAGIC),
    ".jpg": ("image/jpeg", JPEG_MAGIC),
    ".jpeg": ("image/jpeg", JPEG_MAGIC),
}


async def read_bounded_upload(upload_file: UploadFile, max_bytes: Optional[int] = None) -> bytes:
    limit = max_bytes if max_bytes is not None else settings.MAX_UPLOAD_BYTES
    chunks: list[bytes] = []
    total = 0

    while True:
        chunk = await upload_file.read(READ_CHUNK_BYTES)
        if not chunk:
            break
        total += len(chunk)
        if total > limit:
            raise HTTPException(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                detail=f"Arquivo excede o limite máximo permitido de {limit} bytes.",
            )
        chunks.append(chunk)

    data = b"".join(chunks)
    if not data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Arquivo enviado está vazio.",
        )
    return data


def _validate_pdf_structure(data: bytes, max_pages: Optional[int] = None) -> None:
    page_limit = max_pages if max_pages is not None else settings.MAX_PDF_PAGES
    try:
        with pymupdf.open(stream=data, filetype="pdf") as doc:
            page_count = doc.page_count
            if page_count <= 0:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="PDF inválido ou sem páginas.",
                )
            if page_count > page_limit:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=f"PDF excede o limite máximo de {page_limit} páginas.",
                )
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Arquivo PDF corrompido ou ilegível.",
        )


def validate_pdf_upload(filename: Optional[str], data: bytes, max_pages: Optional[int] = None) -> str:
    ext = Path(filename or "").suffix.lower()
    if ext != ".pdf":
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Somente arquivos PDF (.pdf) são aceitos.",
        )

    if not data.startswith(PDF_MAGIC):
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Conteúdo do arquivo não corresponde a um PDF válido.",
        )

    _validate_pdf_structure(data, max_pages=max_pages)
    return ".pdf"


def validate_service_order_attachment(
    filename: Optional[str], data: bytes, max_pages: Optional[int] = None
) -> tuple[str, str]:
    """Returns (normalized_extension, content_type)."""
    ext = Path(filename or "").suffix.lower()
    if ext not in ALLOWED_OS_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Tipo de arquivo não permitido. Envie PDF, PNG ou JPG.",
        )

    content_type, expected_magic = ALLOWED_OS_EXTENSIONS[ext]
    if not data.startswith(expected_magic):
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Conteúdo do arquivo não corresponde à extensão declarada.",
        )

    if ext == ".pdf":
        _validate_pdf_structure(data, max_pages=max_pages)

    return ext, content_type
