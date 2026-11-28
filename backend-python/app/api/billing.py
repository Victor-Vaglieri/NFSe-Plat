import io
import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, status
from lxml import etree
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import cm
from reportlab.pdfgen import canvas
from signxml import XMLSigner
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import settings
from app.database import get_db_app, get_db_auth
from app.models.contract import Contract
from app.models.invoice import Invoice
from app.models.service_order import ServiceOrder
from app.models.tenant import Tenant
from app.models.user import User
from app.services.storage import get_document_storage

router = APIRouter()
logger = logging.getLogger(__name__)
BACKEND_ROOT = Path(__file__).resolve().parents[2]


class XMLSigningError(RuntimeError):
    """Raised when digital XML signing fails (fail-closed, never falls back to unsigned XML)."""


def _resolve_signing_artifact(configured_path: str) -> Path:
    path = Path(configured_path)
    if path.is_absolute():
        return path
    if path.is_file():
        return path
    return BACKEND_ROOT / path


def sign_xml(xml_bytes: bytes) -> str:
    key_path = _resolve_signing_artifact(settings.SIGNING_KEY_PATH)
    cert_path = _resolve_signing_artifact(settings.SIGNING_CERT_PATH)
    try:
        key_data = key_path.read_bytes()
        cert_data = cert_path.read_bytes()
        root = etree.fromstring(xml_bytes)
        signed_root = XMLSigner(
            c14n_algorithm="http://www.w3.org/2001/10/xml-exc-c14n#",
            signature_algorithm="rsa-sha256",
            digest_algorithm="sha256",
        ).sign(root, key=key_data, cert=cert_data)
        return etree.tostring(signed_root, encoding="unicode")
    except Exception as exc:
        raise XMLSigningError("Falha ao assinar XML digitalmente.") from exc


def _build_rps_xml(os_model: ServiceOrder, contract: Contract, tenant: Tenant, issued_at: datetime) -> bytes:
    rps_root = etree.Element("Rps")
    inf = etree.SubElement(rps_root, "InfDeclaracaoPrestacaoServico", id=f"rps{os_model.id}")

    inner_rps = etree.SubElement(inf, "Rps")
    ident = etree.SubElement(inner_rps, "IdentificacaoRps")
    etree.SubElement(ident, "Numero").text = str(os_model.id)
    etree.SubElement(ident, "Serie").text = "UN"
    etree.SubElement(ident, "Tipo").text = "1"
    etree.SubElement(inner_rps, "DataEmissao").text = issued_at.isoformat()
    etree.SubElement(inner_rps, "Status").text = "1"

    servico = etree.SubElement(inf, "Servico")
    valores = etree.SubElement(servico, "Valores")
    etree.SubElement(valores, "ValorServicos").text = f"{os_model.value:.2f}"
    etree.SubElement(servico, "Discriminacao").text = os_model.description or ""

    prestador = etree.SubElement(inf, "Prestador")
    etree.SubElement(prestador, "Cnpj").text = tenant.cnpj
    etree.SubElement(prestador, "RazaoSocial").text = tenant.name

    tomador = etree.SubElement(inf, "Tomador")
    ident_tomador = etree.SubElement(tomador, "IdentificacaoTomador")
    cpf_cnpj = etree.SubElement(ident_tomador, "CpfCnpj")
    etree.SubElement(cpf_cnpj, "Cnpj").text = contract.client_cnpj or ""
    etree.SubElement(tomador, "RazaoSocial").text = contract.client_name or ""

    return etree.tostring(rps_root, encoding="utf-8")


def generate_simulation_danfe_bytes(
    os_model: ServiceOrder,
    contract: Contract,
    tenant: Tenant,
    issued_at: datetime,
) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    _width, height = A4

    c.setFont("Helvetica-Bold", 16)
    c.drawString(2 * cm, height - 2 * cm, "SIMULAÇÃO DE NFS-e - SEM VALOR FISCAL")
    c.setFont("Helvetica-Bold", 11)
    c.drawString(2 * cm, height - 3 * cm, "AMBIENTE DE SIMULAÇÃO (BILLING_MODE=SIMULATION) - DOCUMENTO NÃO FISCAL")

    c.setFont("Helvetica", 10)
    c.drawString(2 * cm, height - 5 * cm, f"Prestador: {tenant.name} (CNPJ: {tenant.cnpj})")
    c.drawString(2 * cm, height - 5.6 * cm, f"Tomador: {contract.client_name} (CNPJ: {contract.client_cnpj})")

    c.drawString(2 * cm, height - 7 * cm, "Descrição do Serviço:")
    c.drawString(2 * cm, height - 7.6 * cm, (os_model.description or "")[:100])

    c.drawString(2 * cm, height - 9 * cm, f"Valor Total: R$ {os_model.value:.2f}")
    c.drawString(2 * cm, height - 9.6 * cm, f"Data de Simulação: {issued_at.strftime('%d/%m/%Y %H:%M UTC')}")

    c.setFont("Helvetica", 7)
    c.drawString(
        2 * cm,
        2 * cm,
        "XML Assinado Digitalmente (RSA-SHA256) - Exclusivo para Simulação; excluído de receita fiscal e SPED.",
    )

    c.save()
    return buf.getvalue()


@router.post("/issue/{service_order_id}")
def issue_invoice(
    service_order_id: int,
    db: Session = Depends(get_db_app),
    db_auth: Session = Depends(get_db_auth),
    current_user: User = Depends(get_current_user),
):
    if settings.BILLING_MODE != "SIMULATION":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Emissão em modo PRODUCTION está bloqueada até integração com provedor municipal e certificado A1 real.",
        )

    tenant = (
        db_auth.query(Tenant)
        .filter(Tenant.id == current_user.tenant_id, Tenant.is_active.is_(True))
        .first()
    )
    if not tenant or not (tenant.name or "").strip() or not (tenant.cnpj or "").strip():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Dados fiscais da organização (razão social e CNPJ) incompletos para emissão simulada.",
        )

    os_model = (
        db.query(ServiceOrder)
        .filter(
            ServiceOrder.id == service_order_id,
            ServiceOrder.tenant_id == current_user.tenant_id,
        )
        .first()
    )
    if not os_model:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ordem de Serviço não encontrada.")

    if os_model.status == "BILLED":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Esta OS já foi faturada.")

    contract = (
        db.query(Contract)
        .filter(
            Contract.id == os_model.contract_id,
            Contract.tenant_id == current_user.tenant_id,
        )
        .first()
    )
    if not contract:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Contrato associado não encontrado.")

    issued_at = datetime.now(timezone.utc)
    xml_bytes = _build_rps_xml(os_model, contract, tenant, issued_at)

    # Fail closed on ANY signing failure: log details server-side, return generic client error (H5)
    try:
        signed_xml = sign_xml(xml_bytes)
    except XMLSigningError:
        logger.exception("Digital XML signing failed for service_order_id=%s", service_order_id)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Falha ao assinar XML digitalmente.",
        )

    pdf_bytes = generate_simulation_danfe_bytes(os_model, contract, tenant, issued_at)

    storage = get_document_storage()
    xml_key = storage.save_bytes(current_user.tenant_id, "invoices", ".xml", signed_xml.encode("utf-8"))
    try:
        pdf_key = storage.save_bytes(current_user.tenant_id, "invoices", ".pdf", pdf_bytes)
    except Exception:
        storage.delete(xml_key)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Erro ao armazenar artefatos da simulação.",
        )

    unique_suffix = uuid.uuid4().hex[:6]
    new_invoice = Invoice(
        tenant_id=current_user.tenant_id,
        service_order_id=os_model.id,
        invoice_number=f"SIM-{os_model.id}-{unique_suffix}",
        issuer_cnpj=tenant.cnpj,
        issuer_name=tenant.name,
        recipient_cnpj=contract.client_cnpj,
        description=os_model.description,
        total_value=os_model.value,
        issue_date=issued_at.replace(tzinfo=None),
        status="SIMULADA",
        is_simulated=True,
        environment="SIMULATION",
        file_path=pdf_key,
        xml_file_path=xml_key,
        raw_extracted_text=signed_xml,
    )

    try:
        # Atomically claim the ServiceOrder so concurrent requests cannot double-bill
        claimed = (
            db.query(ServiceOrder)
            .filter(
                ServiceOrder.id == os_model.id,
                ServiceOrder.tenant_id == current_user.tenant_id,
                ServiceOrder.status != "BILLED",
            )
            .update({"status": "BILLED"}, synchronize_session=False)
        )
        if claimed == 0:
            db.rollback()
            storage.delete(xml_key)
            storage.delete(pdf_key)
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Esta OS já foi faturada.")

        db.add(new_invoice)
        db.commit()
        db.refresh(new_invoice)
    except HTTPException:
        raise
    except Exception:
        db.rollback()
        storage.delete(xml_key)
        storage.delete(pdf_key)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Erro ao persistir nota fiscal simulada.",
        )

    return {
        "message": "NFS-e simulada emitida e assinada digitalmente (SEM VALOR FISCAL).",
        "mode": "SIMULATION",
        "fiscal_validity": False,
        "status": new_invoice.status,
        "invoice_id": new_invoice.id,
        "pdf_url": f"{settings.API_V1_STR}/invoices/{new_invoice.id}/file",
        "xml_url": f"{settings.API_V1_STR}/invoices/{new_invoice.id}/xml",
    }
