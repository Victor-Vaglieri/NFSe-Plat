from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import require_tenant_admin
from app.database import get_db_auth
from app.models.tenant import Tenant
from app.models.user import User
from app.schemas.tenant import TenantFiscalSettingsResponse, TenantFiscalSettingsUpdate
from app.services.sped_generator import validate_tenant_h2_scope

router = APIRouter()


@router.get("/fiscal-settings", response_model=TenantFiscalSettingsResponse)
def get_tenant_fiscal_settings(
    db_auth: Session = Depends(get_db_auth),
    current_user: User = Depends(require_tenant_admin),
):
    tenant = db_auth.query(Tenant).filter(Tenant.id == current_user.tenant_id).first()
    if not tenant:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Organização não encontrada.")
    return tenant


@router.put("/fiscal-settings", response_model=TenantFiscalSettingsResponse)
def update_tenant_fiscal_settings(
    payload: TenantFiscalSettingsUpdate,
    db_auth: Session = Depends(get_db_auth),
    current_user: User = Depends(require_tenant_admin),
):
    tenant = db_auth.query(Tenant).filter(Tenant.id == current_user.tenant_id).first()
    if not tenant:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Organização não encontrada.")

    h2_errors = validate_tenant_h2_scope(
        tax_regime=payload.tax_regime,
        ind_ativ=payload.ind_ativ,
        cprb_enabled=payload.cprb_enabled,
        is_financial_institution=payload.is_financial_institution,
    )
    if h2_errors:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={
                "message": "Regime ou atividade fiscal não suportado para EFD-Contribuições.",
                "errors": h2_errors,
            },
        )

    data = payload.model_dump(exclude={"is_financial_institution"})
    data["tax_regime"] = data["tax_regime"].strip().upper()
    data["ind_ativ"] = data["ind_ativ"].strip()
    for field, value in data.items():
        setattr(tenant, field, value)

    db_auth.commit()
    db_auth.refresh(tenant)
    return tenant
