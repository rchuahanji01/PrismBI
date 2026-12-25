from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import landscape, letter, portrait
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def generate_pdf_report(
    *,
    output_path: Path,
    report_name: str,
    columns: list[dict[str, str]],
    rows: list[dict[str, Any]],
    template_config: dict[str, Any] | None = None,
) -> Path:
    """Generate a paginated enterprise PDF report using ReportLab."""
    config = template_config or {}
    title = config.get("title") or report_name
    subtitle = config.get("subtitle") or "PrismBI Reporting"
    footer_text = config.get("footer") or "Confidential — Internal Use Only"
    orientation = (config.get("pdf_orientation") or "landscape").lower()
    page_size = landscape(letter) if orientation == "landscape" else portrait(letter)
    currency_cols = set(config.get("currency_columns") or [])
    totals_cols = set(config.get("totals_columns") or [])
    col_mappings: dict[str, str] = config.get("column_mappings") or {}
    col_names = [c["name"] for c in columns]

    output_path.parent.mkdir(parents=True, exist_ok=True)
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    def _draw_header_footer(canvas, doc_obj):
        canvas.saveState()
        width, height = page_size
        # Header line
        canvas.setFont("Helvetica-Bold", 8)
        canvas.setFillColor(colors.HexColor("#334155"))
        canvas.drawString(0.5 * inch, height - 0.4 * inch, f"PrismBI | {title}")
        canvas.setFont("Helvetica", 8)
        canvas.drawRightString(width - 0.5 * inch, height - 0.4 * inch, generated_at)
        canvas.setStrokeColor(colors.HexColor("#CBD5E1"))
        canvas.line(0.5 * inch, height - 0.48 * inch, width - 0.5 * inch, height - 0.48 * inch)

        # Footer line + page number
        canvas.line(0.5 * inch, 0.5 * inch, width - 0.5 * inch, 0.5 * inch)
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.HexColor("#64748B"))
        canvas.drawString(0.5 * inch, 0.33 * inch, footer_text)
        canvas.drawRightString(width - 0.5 * inch, 0.33 * inch, f"Page {doc_obj.page}")
        canvas.restoreState()

    doc = SimpleDocTemplate(
        str(output_path),
        pagesize=page_size,
        leftMargin=0.5 * inch,
        rightMargin=0.5 * inch,
        topMargin=0.65 * inch,
        bottomMargin=0.65 * inch,
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle("BFTitle", parent=styles["Heading1"], fontSize=14, textColor=colors.HexColor("#0F172A"))
    sub_style = ParagraphStyle("BFSub", parent=styles["Normal"], fontSize=9, textColor=colors.HexColor("#475569"))
    cell_style = ParagraphStyle("BFCell", parent=styles["Normal"], fontSize=7.5, leading=9)
    header_cell_style = ParagraphStyle(
        "BFHeaderCell", parent=styles["Normal"], fontSize=8, leading=10, textColor=colors.white, fontName="Helvetica-Bold"
    )

    elements = [
        Paragraph(escape(str(title)), title_style),
        Paragraph(f"{escape(str(subtitle))} · Rows: {len(rows)}", sub_style),
        Spacer(1, 0.15 * inch),
    ]

    if not col_names:
        elements.append(Paragraph("No columns returned by query.", styles["Normal"]))
    else:
        table_data: list[list[Any]] = [
            [Paragraph(escape(str(col_mappings.get(c, c))), header_cell_style) for c in col_names]
        ]

        totals: dict[str, Decimal] = {c: Decimal(0) for c in totals_cols}
        for row in rows:
            row_cells = []
            for c in col_names:
                val = row.get(c)
                if c in totals_cols and isinstance(val, (int, float, Decimal)):
                    totals[c] += Decimal(str(val))
                if c in currency_cols and isinstance(val, (int, float, Decimal)):
                    text_val = f"${val:,.2f}"
                elif val is None:
                    text_val = ""
                else:
                    text_val = str(val)
                row_cells.append(Paragraph(escape(text_val), cell_style))
            table_data.append(row_cells)

        if totals_cols and rows:
            total_row = []
            for idx, c in enumerate(col_names):
                if idx == 0:
                    total_row.append(Paragraph("<b>TOTAL</b>", cell_style))
                elif c in totals_cols:
                    formatted = f"${totals[c]:,.2f}" if c in currency_cols else f"{totals[c]:,.2f}"
                    total_row.append(Paragraph(f"<b>{formatted}</b>", cell_style))
                else:
                    total_row.append(Paragraph("", cell_style))
            table_data.append(total_row)

        avail_width = page_size[0] - 1.0 * inch
        col_widths = [avail_width / len(col_names)] * len(col_names)

        table = Table(table_data, colWidths=col_widths, repeatRows=1)
        style_cmds = [
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E3A8A")),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]
        if totals_cols and rows:
            style_cmds.append(("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#E2E8F0")))
        table.setStyle(TableStyle(style_cmds))
        elements.append(table)

    doc.build(elements, onFirstPage=_draw_header_footer, onLaterPages=_draw_header_footer)
    return output_path
