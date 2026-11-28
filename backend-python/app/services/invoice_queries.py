from datetime import datetime, timezone

from sqlalchemy import and_, func, or_
from sqlalchemy.orm import Session

from app.models.invoice import Invoice
from app.models.service_order import ServiceOrder


def month_date_range(year: int, month: int) -> tuple[datetime, datetime]:
    """Returns half-open [start, next_month_start) naive UTC bounds for a calendar month."""
    start = datetime(year, month, 1, 0, 0, 0)
    if month == 12:
        end_exclusive = datetime(year + 1, 1, 1, 0, 0, 0)
    else:
        end_exclusive = datetime(year, month + 1, 1, 0, 0, 0)
    return start, end_exclusive


def query_tenant_invoices_for_month(
    db: Session,
    tenant_id: int,
    year: int,
    month: int,
    *,
    exclude_simulated: bool = False,
) -> list[Invoice]:
    """
    SARGable half-open month query preserving D8 COALESCE(issue_date, created_at) semantics:
    - Uses ix_invoices_tenant_issue_date when issue_date IS NOT NULL (naive DateTime)
    - Uses ix_invoices_tenant_created_at when issue_date IS NULL (timezone-aware UTC DateTime)
    """
    start_naive, end_naive = month_date_range(year, month)
    start_utc = start_naive.replace(tzinfo=timezone.utc)
    end_utc = end_naive.replace(tzinfo=timezone.utc)

    date_predicate = or_(
        and_(
            Invoice.issue_date.is_not(None),
            Invoice.issue_date >= start_naive,
            Invoice.issue_date < end_naive,
        ),
        and_(
            Invoice.issue_date.is_(None),
            Invoice.created_at >= start_utc,
            Invoice.created_at < end_utc,
        ),
    )

    query = db.query(Invoice).filter(
        Invoice.tenant_id == tenant_id,
        date_predicate,
    )
    if exclude_simulated:
        query = query.filter(
            or_(Invoice.is_simulated.is_(False), Invoice.is_simulated.is_(None)),
            or_(Invoice.status != "SIMULADA", Invoice.status.is_(None)),
        )

    effective_date = func.coalesce(Invoice.issue_date, Invoice.created_at)
    return query.order_by(effective_date.asc(), Invoice.id.asc()).all()


def query_tenant_pending_service_orders(db: Session, tenant_id: int) -> list[ServiceOrder]:
    return (
        db.query(ServiceOrder)
        .filter(
            ServiceOrder.tenant_id == tenant_id,
            ServiceOrder.status.in_(("PENDING", "PENDENTE")),
        )
        .order_by(ServiceOrder.execution_date.asc(), ServiceOrder.id.asc())
        .all()
    )
