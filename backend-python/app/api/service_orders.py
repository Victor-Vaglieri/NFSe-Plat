import asyncio
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import settings
from app.database import get_db_app
from app.models.contract import Contract
from app.models.service_order import ServiceOrder
from app.models.user import User
from app.services.storage import PathTraversalError, get_document_storage
from app.services.upload_validator import (
    ALLOWED_OS_EXTENSIONS,
    read_bounded_upload,
    validate_service_order_attachment,
)

router = APIRouter()


class ServiceOrderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    contract_id: int
    description: str
    execution_date: datetime
    value: float
    status: str
    file_path: Optional[str]


@router.get("/", response_model=List[ServiceOrderOut])
def get_service_orders(
    db: Session = Depends(get_db_app),
    current_user: User = Depends(get_current_user),
):
    return (
        db.query(ServiceOrder)
        .filter(ServiceOrder.tenant_id == current_user.tenant_id)
        .all()
    )


@router.post("/", response_model=ServiceOrderOut)
async def create_service_order(
    contract_id: int = Form(...),
    description: str = Form(...),
    value: float = Form(...),
    file: Optional[UploadFile] = File(None),
    db: Session = Depends(get_db_app),
    current_user: User = Depends(get_current_user),
):
    contract = (
        db.query(Contract)
        .filter(Contract.id == contract_id, Contract.tenant_id == current_user.tenant_id)
        .first()
    )
    if not contract:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Contrato não encontrado.")

    storage = get_document_storage()
    storage_key: Optional[str] = None
    if file is not None:
        raw_bytes = await read_bounded_upload(file, max_bytes=settings.MAX_UPLOAD_BYTES)
        ext, _ = await asyncio.to_thread(
            validate_service_order_attachment,
            file.filename,
            raw_bytes,
            settings.MAX_PDF_PAGES,
        )
        storage_key = storage.save_bytes(current_user.tenant_id, "service_orders", ext, raw_bytes)

    os_model = ServiceOrder(
        tenant_id=current_user.tenant_id,
        contract_id=contract_id,
        description=description,
        value=value,
        execution_date=datetime.now(timezone.utc),
        status="PENDING",
        file_path=storage_key,
    )

    try:
        db.add(os_model)
        db.commit()
        db.refresh(os_model)
    except Exception:
        db.rollback()
        if storage_key:
            storage.delete(storage_key)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Erro ao salvar Ordem de Serviço.",
        )
    return os_model


@router.get("/{service_order_id}/file")
def download_service_order_file(
    service_order_id: int,
    db: Session = Depends(get_db_app),
    current_user: User = Depends(get_current_user),
):
    os_model = (
        db.query(ServiceOrder)
        .filter(
            ServiceOrder.id == service_order_id,
            ServiceOrder.tenant_id == current_user.tenant_id,
        )
        .first()
    )
    if not os_model or not os_model.file_path:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Anexo da OS não encontrado.")

    storage = get_document_storage()
    try:
        disk_path = storage.get_existing_path(os_model.file_path)
    except (PathTraversalError, FileNotFoundError):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Anexo da OS não encontrado.")

    ext = Path(disk_path.name).suffix.lower()
    media_type = ALLOWED_OS_EXTENSIONS.get(ext, ("application/octet-stream", b""))[0]
    safe_ext = ext if ext in ALLOWED_OS_EXTENSIONS else ".bin"
    return FileResponse(
        path=str(disk_path),
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="service_order_{os_model.id}{safe_ext}"',
            "X-Content-Type-Options": "nosniff",
        },
    )
