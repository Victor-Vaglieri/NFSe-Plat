import asyncio
import re
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import settings
from app.database import get_db_app
from app.models.invoice import Invoice
from app.models.service_order import ServiceOrder
from app.models.user import User
from app.schemas.invoice import InvoiceFiscalDataResponse, InvoiceFiscalDataUpdate
from app.services import ocr
from app.services.sped_generator import (
    VALID_REVENUE_CSTS,
    parse_non_negative_decimal,
    sanitize_text,
    validate_b2b_participant_fields,
)
from app.services.storage import PathTraversalError, get_document_storage
from app.services.upload_validator import read_bounded_upload, validate_pdf_upload

router = APIRouter()


@router.post("/upload")
async def upload_invoice(
    file: UploadFile = File(...),
    service_order_id: Optional[int] = Form(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db_app),
):
    if service_order_id is not None:
        so = (
            db.query(ServiceOrder)
            .filter(
                ServiceOrder.id == service_order_id,
                ServiceOrder.tenant_id == current_user.tenant_id,
            )
            .first()
        )
        if not so:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Ordem de Serviço não encontrada.",
            )

    # 1. Stream-read with hard byte ceiling BEFORE disk write or PDF parsing (H4)
    raw_bytes = await read_bounded_upload(file, max_bytes=settings.MAX_UPLOAD_BYTES)

    # 2. Verify extension (.pdf/.PDF), magic header (%PDF-), PDF structure & page cap off event loop
    ext = await asyncio.to_thread(
        validate_pdf_upload,
        file.filename,
        raw_bytes,
        settings.MAX_PDF_PAGES,
    )

    # 3. Store under tenant-scoped UUID key (never trusts client filename)
    storage = get_document_storage()
    storage_key = storage.save_bytes(current_user.tenant_id, "invoices", ext, raw_bytes)
    disk_path = storage.resolve_path(storage_key)

    # 4. Run bounded OCR/extraction off the event loop; clean up file on any failure
    try:
        raw_text = await ocr.extract_text_from_pdf_bounded(
            str(disk_path),
            timeout_seconds=settings.OCR_TIMEOUT_SECONDS,
        )
        extracted_data = ocr.parse_nfs_e_data(raw_text)
    except ocr.OCRTimeoutError:
        storage.delete(storage_key)
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="Tempo limite excedido ao processar o PDF.",
        )
    except ocr.PDFValidationError as exc:
        storage.delete(storage_key)
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        )
    except Exception:
        storage.delete(storage_key)
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Erro durante o processamento do PDF/OCR.",
        )

    issue_date_obj = None
    if extracted_data.get("issue_date"):
        try:
            issue_date_obj = datetime.strptime(extracted_data["issue_date"], "%d/%m/%Y")
        except ValueError:
            pass

    invoice = Invoice(
        tenant_id=current_user.tenant_id,
        document_type="NFS-e",
        invoice_number=extracted_data.get("invoice_number"),
        issuer_cnpj=extracted_data.get("issuer_cnpj"),
        total_value=extracted_data.get("total_value"),
        description=extracted_data.get("description"),
        issue_date=issue_date_obj,
        status="PROCESSADO",
        is_simulated=False,
        environment="UPLOAD",
        file_path=storage_key,
        service_order_id=service_order_id,
        raw_extracted_text=extracted_data.get("raw_text"),
    )

    try:
        db.add(invoice)
        db.commit()
        db.refresh(invoice)
    except Exception:
        db.rollback()
        storage.delete(storage_key)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Erro ao registrar nota fiscal.",
        )

    return {
        "message": "Nota fiscal processada com sucesso!",
        "invoice_id": invoice.id,
        "download_url": f"{settings.API_V1_STR}/invoices/{invoice.id}/file",
        "extracted_data": {
            "invoice_number": invoice.invoice_number,
            "issuer_cnpj": invoice.issuer_cnpj,
            "total_value": invoice.total_value,
            "status": invoice.status,
        },
    }


@router.get("/")
def list_invoices(
    response: Response,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db_app),
):
    base_query = db.query(Invoice).filter(Invoice.tenant_id == current_user.tenant_id)
    total = base_query.count()
    invoices = (
        base_query.order_by(Invoice.created_at.desc(), Invoice.id.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    response.headers["X-Total-Count"] = str(total)
    return invoices


@router.get("/{invoice_id}/file")
def download_invoice_pdf(
    invoice_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db_app),
):
    invoice = (
        db.query(Invoice)
        .filter(Invoice.id == invoice_id, Invoice.tenant_id == current_user.tenant_id)
        .first()
    )
    if not invoice or not invoice.file_path:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Arquivo da nota não encontrado.")

    storage = get_document_storage()
    try:
        disk_path = storage.get_existing_path(invoice.file_path)
    except (PathTraversalError, FileNotFoundError):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Arquivo da nota não encontrado.")

    return FileResponse(
        path=str(disk_path),
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="invoice_{invoice.id}.pdf"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/{invoice_id}/xml")
def download_invoice_xml(
    invoice_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db_app),
):
    invoice = (
        db.query(Invoice)
        .filter(Invoice.id == invoice_id, Invoice.tenant_id == current_user.tenant_id)
        .first()
    )
    if not invoice or not invoice.xml_file_path:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="XML da nota não encontrado.")

    storage = get_document_storage()
    try:
        disk_path = storage.get_existing_path(invoice.xml_file_path)
    except (PathTraversalError, FileNotFoundError):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="XML da nota não encontrado.")

    return FileResponse(
        path=str(disk_path),
        media_type="application/xml",
        headers={
            "Content-Disposition": f'attachment; filename="invoice_{invoice.id}.xml"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.patch("/{invoice_id}/fiscal-data", response_model=InvoiceFiscalDataResponse)
def update_invoice_fiscal_data(
    invoice_id: int,
    payload: InvoiceFiscalDataUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db_app),
):
    invoice = (
        db.query(Invoice)
        .filter(Invoice.id == invoice_id, Invoice.tenant_id == current_user.tenant_id)
        .first()
    )
    if not invoice:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Nota fiscal não encontrada.")

    status_val = (invoice.status or "").strip().upper()
    if bool(invoice.is_simulated) or status_val == "SIMULADA":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={
                "message": "Notas fiscais simuladas não aceitam dados fiscais para EFD-Contribuições.",
                "errors": [{"field": "status", "reason": "Nota fiscal simulada excluída do escopo fiscal."}],
            },
        )

    updates = payload.model_dump(exclude_unset=True)
    errors: list[dict[str, str]] = []

    for cst_field in ("cst_pis", "cst_cofins"):
        if cst_field in updates:
            val = sanitize_text(updates[cst_field], 2)
            if val and val not in VALID_REVENUE_CSTS:
                errors.append(
                    {
                        "field": cst_field,
                        "reason": f"{cst_field.upper()} {val!r} inválido ou não suportado no Lucro Presumido.",
                    }
                )
            updates[cst_field] = val or None

    for num_field in ("aliq_pis", "aliq_cofins", "vl_bc_pis", "vl_bc_cofins", "vl_iss"):
        if num_field in updates and updates[num_field] is not None:
            parsed = parse_non_negative_decimal(updates[num_field])
            if parsed is None:
                errors.append(
                    {
                        "field": num_field,
                        "reason": f"{num_field} deve ser um número finito e não negativo (>= 0).",
                    }
                )
            else:
                updates[num_field] = float(parsed)

    if "nat_rec" in updates:
        raw_nat = sanitize_text(updates["nat_rec"])
        if raw_nat:
            if not re.fullmatch(r"\d{3}", raw_nat):
                errors.append({"field": "nat_rec", "reason": "nat_rec deve conter exatamente 3 dígitos."})
            updates["nat_rec"] = raw_nat
        else:
            updates["nat_rec"] = None

    for text_field, max_len in (
        ("cod_item", 60),
        ("cod_lst", 5),
        ("recipient_name", 100),
        ("recipient_address", 60),
        ("recipient_cod_pais", None),
        ("recipient_cod_mun", None),
        ("recipient_cnpj", None),
    ):
        if text_field in updates:
            cleaned = sanitize_text(updates[text_field], max_len)
            updates[text_field] = cleaned or None

    participant_dependent_fields = (
        "recipient_name",
        "recipient_cod_pais",
        "recipient_cod_mun",
        "recipient_address",
    )
    if "recipient_cnpj" in updates and updates["recipient_cnpj"] is None:
        explicit_non_null_dependents = [
            field for field in participant_dependent_fields if updates.get(field) is not None
        ]
        if not explicit_non_null_dependents:
            for field in participant_dependent_fields:
                updates[field] = None
        else:
            for field in participant_dependent_fields:
                if field not in updates:
                    updates[field] = None

    # Validate effective B2B participant state (after applying partial updates)
    effective_cnpj = updates.get("recipient_cnpj", invoice.recipient_cnpj)
    effective_name = updates.get("recipient_name", invoice.recipient_name)
    effective_pais = updates.get("recipient_cod_pais", invoice.recipient_cod_pais)
    effective_mun = updates.get("recipient_cod_mun", invoice.recipient_cod_mun)
    effective_addr = updates.get("recipient_address", invoice.recipient_address)

    participant, participant_errors = validate_b2b_participant_fields(
        recipient_cnpj=effective_cnpj,
        recipient_name=effective_name,
        recipient_cod_pais=effective_pais,
        recipient_cod_mun=effective_mun,
        recipient_address=effective_addr,
    )
    errors.extend(participant_errors)

    if errors:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={"message": "Dados fiscais ou de participante inválidos.", "errors": errors},
        )

    if participant is not None:
        updates["recipient_cnpj"] = participant["cnpj"]
        updates["recipient_name"] = participant["name"]
        updates["recipient_cod_pais"] = participant["cod_pais"]
        updates["recipient_cod_mun"] = participant["cod_mun"]
        updates["recipient_address"] = participant["address"]

    for field, value in updates.items():
        setattr(invoice, field, value)

    db.commit()
    db.refresh(invoice)
    return invoice
