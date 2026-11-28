from datetime import datetime, timedelta, timezone
from typing import List

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from fastapi.responses import FileResponse, PlainTextResponse
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database import get_db_app, get_db_auth
from app.models.report import Report
from app.models.tenant import Tenant
from app.models.user import User
from app.schemas.report import ReportOut, ReportRequest, parse_reference_month
from app.services.invoice_queries import query_tenant_invoices_for_month
from app.services.report_generator import generate_monthly_report_task
from app.services.sped_generator import SpedGenerator, SpedValidationError
from app.services.storage import PathTraversalError, get_document_storage

router = APIRouter()


@router.post("/", response_model=ReportOut)
def request_report(
    req: ReportRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db_app),
    current_user: User = Depends(get_current_user),
):
    twenty_four_hours_ago = datetime.now(timezone.utc) - timedelta(hours=24)
    existing = (
        db.query(Report)
        .filter(
            Report.tenant_id == current_user.tenant_id,
            Report.reference_month == req.reference_month,
            Report.created_at >= twenty_four_hours_ago,
        )
        .order_by(Report.created_at.desc())
        .first()
    )

    if existing:
        return existing

    new_report = Report(
        tenant_id=current_user.tenant_id,
        reference_month=req.reference_month,
        status="PENDING",
    )
    db.add(new_report)
    db.commit()
    db.refresh(new_report)

    background_tasks.add_task(
        generate_monthly_report_task,
        report_id=new_report.id,
        tenant_id=current_user.tenant_id,
        reference_month=req.reference_month,
    )

    return new_report


@router.get("/", response_model=List[ReportOut])
def list_reports(
    db: Session = Depends(get_db_app),
    current_user: User = Depends(get_current_user),
):
    return (
        db.query(Report)
        .filter(Report.tenant_id == current_user.tenant_id)
        .order_by(Report.created_at.desc())
        .limit(12)
        .all()
    )


@router.get("/{report_id}/download")
def download_report(
    report_id: int,
    db: Session = Depends(get_db_app),
    current_user: User = Depends(get_current_user),
):
    report = (
        db.query(Report)
        .filter(Report.id == report_id, Report.tenant_id == current_user.tenant_id)
        .first()
    )
    if not report or not report.file_path:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Relatório não encontrado.")

    storage = get_document_storage()
    try:
        disk_path = storage.get_existing_path(report.file_path)
    except (PathTraversalError, FileNotFoundError):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Arquivo do relatório não encontrado.")

    safe_month = "".join(ch for ch in (report.reference_month or "report") if ch.isdigit() or ch == "-")
    return FileResponse(
        path=str(disk_path),
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="report_{safe_month}_{report.id}.pdf"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/sped/{reference_month}", response_class=PlainTextResponse)
def generate_sped(
    reference_month: str,
    db: Session = Depends(get_db_app),
    db_auth: Session = Depends(get_db_auth),
    current_user: User = Depends(get_current_user),
):
    try:
        year, month = parse_reference_month(reference_month)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={
                "message": "Mês de referência inválido para EFD-Contribuições.",
                "errors": [{"field": "reference_month", "reason": str(exc)}],
            },
        )

    tenant = db_auth.query(Tenant).filter(Tenant.id == current_user.tenant_id).first()
    if not tenant:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={"message": "Organização não encontrada.", "errors": [{"field": "tenant", "reason": "Tenant não encontrado."}]},
        )

    normalized_month = f"{year:04d}-{month:02d}"
    month_invoices = query_tenant_invoices_for_month(
        db,
        current_user.tenant_id,
        year,
        month,
        exclude_simulated=True,
    )

    generator = SpedGenerator(
        tenant=tenant,
        reference_month=normalized_month,
        invoices=month_invoices,
    )
    try:
        sped_content = generator.generate()
    except SpedValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=exc.to_detail(),
        )

    headers = {
        "Content-Disposition": f'attachment; filename="SPED_{current_user.tenant_id}_{normalized_month}.txt"',
        "X-Content-Type-Options": "nosniff",
    }
    return PlainTextResponse(content=sped_content, headers=headers)
