import io
from datetime import datetime, timezone

import pymupdf
from reportlab.graphics.charts.legends import Legend
from reportlab.graphics.charts.piecharts import Pie
from reportlab.graphics.shapes import Drawing
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import HRFlowable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.database import SessionLocalApp
from app.models.report import Report
from app.schemas.report import parse_reference_month
from app.services.invoice_queries import (
    query_tenant_invoices_for_month,
    query_tenant_pending_service_orders,
)
from app.services.storage import PathTraversalError, get_document_storage


def generate_monthly_report_task(report_id: int, tenant_id: int, reference_month: str):
    db = SessionLocalApp()
    try:
        report = db.query(Report).filter(Report.id == report_id, Report.tenant_id == tenant_id).first()
        if not report:
            return

        year, month = parse_reference_month(reference_month)
        year_str = f"{year:04d}"
        month_str = f"{month:02d}"

        # M3: Push month range & pending OS filtering to SQL
        month_invoices = query_tenant_invoices_for_month(db, tenant_id, year, month)
        pending_os = query_tenant_pending_service_orders(db, tenant_id)

        # Build base PDF in memory
        base_buf = io.BytesIO()
        doc = SimpleDocTemplate(
            base_buf,
            pagesize=A4,
            rightMargin=40,
            leftMargin=40,
            topMargin=40,
            bottomMargin=40,
        )
        elements = []
        styles = getSampleStyleSheet()

        title_style = ParagraphStyle(
            "CustomTitle",
            parent=styles["Heading1"],
            fontSize=24,
            textColor=colors.HexColor("#1e1b4b"),
            spaceAfter=5,
        )
        subtitle_style = ParagraphStyle(
            "CustomSubtitle",
            parent=styles["Normal"],
            fontSize=12,
            textColor=colors.HexColor("#64748b"),
            spaceAfter=20,
        )
        heading_style = ParagraphStyle(
            "CustomHeading",
            parent=styles["Heading2"],
            fontSize=16,
            textColor=colors.HexColor("#334155"),
            spaceBefore=20,
            spaceAfter=10,
        )
        normal_style = styles["Normal"]

        elements.append(Paragraph("<b>Antigravity SaaS</b> - Relatório Gerencial", title_style))
        elements.append(
            Paragraph(
                f"Referência: <b>{month_str}/{year_str}</b> | Gerado em: "
                f"{datetime.now(timezone.utc).strftime('%d/%m/%Y %H:%M UTC')}",
                subtitle_style,
            )
        )
        elements.append(HRFlowable(width="100%", thickness=2, color=colors.HexColor("#e2e8f0"), spaceAfter=20))

        # 1. Summary & chart (D6: exclude simulated invoices from confirmed fiscal revenue)
        status_sums: dict[str, float] = {}
        for inv in month_invoices:
            st = inv.status or "INDEFINIDO"
            val = inv.total_value or 0.0
            status_sums[st] = status_sums.get(st, 0.0) + val

        total_invoices_value = sum(status_sums.values())
        total_processed = sum(
            inv.total_value
            for inv in month_invoices
            if not inv.is_simulated
            and inv.status in ("PROCESSED", "PROCESSADO", "EMITIDA", "BILLED")
            and inv.total_value
        )

        summary_table = Table(
            [
                [
                    Paragraph("<b>Volume Total Bruto:</b>", normal_style),
                    Paragraph(f"<font color='#1e293b'><b>R$ {total_invoices_value:,.2f}</b></font>", normal_style),
                ],
                [
                    Paragraph("<b>Faturamento Fiscal Confirmado:</b>", normal_style),
                    Paragraph(f"<font color='#16a34a'><b>R$ {total_processed:,.2f}</b></font>", normal_style),
                ],
                [
                    Paragraph("<b>Total de Notas:</b>", normal_style),
                    Paragraph(f"{len(month_invoices)} notas registradas", normal_style),
                ],
            ],
            colWidths=[170, 230],
        )
        summary_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f8fafc")),
                    ("PADDING", (0, 0), (-1, -1), 8),
                    ("BOX", (0, 0), (-1, -1), 1, colors.HexColor("#e2e8f0")),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ]
            )
        )

        elements.append(Paragraph("Resumo Financeiro", heading_style))
        elements.append(summary_table)
        elements.append(Spacer(1, 20))

        if total_invoices_value > 0:
            d = Drawing(400, 180)
            pc = Pie()
            pc.x = 20
            pc.y = 20
            pc.width = 140
            pc.height = 140

            palette = [
                colors.HexColor("#10b981"),
                colors.HexColor("#f59e0b"),
                colors.HexColor("#ef4444"),
                colors.HexColor("#3b82f6"),
                colors.HexColor("#8b5cf6"),
            ]

            data = []
            labels = []
            colors_list = []
            for i, (k, v) in enumerate(status_sums.items()):
                if v > 0:
                    data.append(v)
                    labels.append(f"{k} (R$ {v:,.2f})")
                    colors_list.append(palette[i % len(palette)])

            pc.data = data
            pc.labels = []
            for i, color in enumerate(colors_list):
                pc.slices[i].fillColor = color
                pc.slices[i].strokeColor = colors.white
                pc.slices[i].strokeWidth = 1

            d.add(pc)

            legend = Legend()
            legend.x = 200
            legend.y = 140
            legend.dx = 10
            legend.dy = 10
            legend.fontName = "Helvetica"
            legend.fontSize = 10
            legend.boxAnchor = "nw"
            legend.columnMaximum = 10
            legend.strokeWidth = 0
            legend.strokeColor = colors.transparent
            legend.colorNamePairs = [(colors_list[i], labels[i]) for i in range(len(data))]
            d.add(legend)

            elements.append(d)
            elements.append(Spacer(1, 20))

        # 2. Invoices table
        elements.append(Paragraph("Detalhamento de Notas Fiscais", heading_style))
        table_data = [["ID", "Documento", "Emissor", "Status", "Valor"]]
        for inv in month_invoices:
            val = f"R$ {inv.total_value:,.2f}" if inv.total_value else "-"
            issuer = inv.issuer_name or inv.issuer_cnpj or "-"
            if len(issuer) > 20:
                issuer = issuer[:17] + "..."
            table_data.append([str(inv.id), inv.document_type, issuer, inv.status, val])

        if len(table_data) > 1:
            t = Table(table_data, colWidths=[30, 80, 150, 90, 90])
            t.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#4f46e5")),
                        ("TEXTCOLOR", (0, 0), (-1, 0), colors.whitesmoke),
                        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                        ("BOTTOMPADDING", (0, 0), (-1, 0), 8),
                        ("TOPPADDING", (0, 0), (-1, 0), 8),
                        ("BACKGROUND", (0, 1), (-1, -1), colors.HexColor("#f8fafc")),
                        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
                        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
                        ("FONTSIZE", (0, 1), (-1, -1), 9),
                    ]
                )
            )
            elements.append(t)
        else:
            elements.append(Paragraph("Nenhuma nota fiscal registrada neste período.", normal_style))

        elements.append(Spacer(1, 20))

        # 3. Pending OS table
        elements.append(Paragraph("Ações Necessárias: OS Pendentes de Faturamento", heading_style))
        if pending_os:
            os_table_data = [["ID", "Descrição do Serviço", "Data", "Valor"]]
            for os_obj in pending_os:
                date_str = "-"
                if isinstance(os_obj.execution_date, str):
                    date_str = os_obj.execution_date[:10]
                elif isinstance(os_obj.execution_date, datetime):
                    date_str = os_obj.execution_date.strftime("%Y-%m-%d")

                val = f"R$ {os_obj.value:,.2f}" if os_obj.value else "-"
                desc = (
                    os_obj.description[:45] + "..."
                    if os_obj.description and len(os_obj.description) > 45
                    else os_obj.description
                )
                os_table_data.append([str(os_obj.id), desc or "-", date_str, val])

            t_os = Table(os_table_data, colWidths=[40, 240, 80, 80])
            t_os.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#dc2626")),
                        ("TEXTCOLOR", (0, 0), (-1, 0), colors.whitesmoke),
                        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                        ("BOTTOMPADDING", (0, 0), (-1, 0), 8),
                        ("TOPPADDING", (0, 0), (-1, 0), 8),
                        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#fef2f2")]),
                        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#fca5a5")),
                        ("FONTSIZE", (0, 1), (-1, -1), 9),
                    ]
                )
            )
            elements.append(t_os)
            elements.append(Spacer(1, 10))
            elements.append(
                Paragraph(
                    f"<font color='#dc2626'><b>Atenção:</b> Existem {len(pending_os)} OS pendentes "
                    "que impactam o faturamento.</font>",
                    normal_style,
                )
            )
        else:
            elements.append(Paragraph("Excelente! Nenhuma Ordem de Serviço atrasada ou pendente.", normal_style))

        doc.build(elements)

        # Merge tenant-owned invoice PDFs via private DocumentStorage (H1)
        storage = get_document_storage()
        with pymupdf.open(stream=base_buf.getvalue(), filetype="pdf") as merged_doc:
            for inv in month_invoices:
                if inv.file_path and inv.file_path.lower().endswith(".pdf"):
                    try:
                        inv_full_path = storage.get_existing_path(inv.file_path)
                        with pymupdf.open(str(inv_full_path)) as inv_pdf:
                            merged_doc.insert_pdf(inv_pdf)
                    except (PathTraversalError, FileNotFoundError, Exception):
                        continue
            final_pdf_bytes = merged_doc.tobytes()

        storage_key = storage.save_bytes(tenant_id, "reports", ".pdf", final_pdf_bytes)
        report.status = "COMPLETED"
        report.file_path = storage_key
        db.commit()
    except Exception:
        try:
            db.rollback()
            report = (
                db.query(Report)
                .filter(Report.id == report_id, Report.tenant_id == tenant_id)
                .first()
            )
            if report:
                report.status = "ERROR"
                db.commit()
        except Exception:
            db.rollback()
    finally:
        db.close()
