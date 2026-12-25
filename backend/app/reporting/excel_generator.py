from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

import openpyxl
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from app.reporting.safety import is_formula_like

NUMBERS = (int, float, Decimal)


def generate_excel_report(
    *,
    output_path: Path,
    report_name: str,
    columns: list[dict[str, str]],
    rows: list[dict[str, Any]],
    template_config: dict[str, Any] | None = None,
    parameters: dict[str, Any] | None = None,
) -> Path:
    """Generate a formatted Excel workbook using openpyxl. Uses write_only mode for large datasets."""
    config = template_config or {}
    title = config.get("title") or report_name
    subtitle = config.get("subtitle") or "PrismBI Reporting"
    footer = config.get("footer") or "Confidential — Internal Use Only"
    currency_cols = set(config.get("currency_columns") or [])
    date_cols = set(config.get("date_columns") or [])
    totals_cols = set(config.get("totals_columns") or [])
    col_mappings: dict[str, str] = config.get("column_mappings") or {}
    col_names = [c["name"] for c in columns]

    output_path.parent.mkdir(parents=True, exist_ok=True)
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    # Large dataset streaming mode
    if len(rows) > 10000:
        wb = openpyxl.Workbook(write_only=True)
        ws = wb.create_sheet(title="Report Data")

        def _cell(value: Any, column: str | None = None) -> WriteOnlyCell:
            cell = WriteOnlyCell(ws, value=value)
            if is_formula_like(value):
                cell.data_type = "s"
            elif isinstance(value, NUMBERS):
                cell.number_format = "$#,##0.00" if column in currency_cols else "#,##0.##"
            return cell

        ws.append([_cell(title)])
        ws.append([_cell(subtitle), f"Generated: {generated_at}"])
        ws.append([])
        ws.append([_cell(col_mappings.get(c, c)) for c in col_names])
        for row in rows:
            ws.append([_cell(row.get(c), c) for c in col_names])
        if totals_cols and rows:
            sums = {
                c: sum(r[c] for r in rows if isinstance(r.get(c), NUMBERS)) for c in col_names if c in totals_cols
            }
            ws.append([
                _cell(sums[c], c) if c in sums else ("TOTAL" if i == 0 else None) for i, c in enumerate(col_names)
            ])
        meta_ws = wb.create_sheet(title="Metadata")
        meta_ws.append(["Report Name", report_name])
        meta_ws.append(["Generated At", generated_at])
        meta_ws.append(["Row Count", len(rows)])
        meta_ws.append(["Parameters", str(parameters or {})])
        meta_ws.append(["Footer", footer])
        wb.save(output_path)
        return output_path

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Report Data"

    # Title & Metadata Banner
    ws["A1"] = title
    ws["A1"].font = Font(name="Calibri", size=14, bold=True, color="0F172A")
    ws["A2"] = f"{subtitle}  |  Generated: {generated_at}"
    ws["A2"].font = Font(name="Calibri", size=10, italic=True, color="475569")

    header_row_idx = 4
    header_fill = PatternFill(start_color="1E3A8A", end_color="1E3A8A", fill_type="solid")
    header_font = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
    thin_side = Side(border_style="thin", color="CBD5E1")
    cell_border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)

    for col_idx, col_name in enumerate(col_names, start=1):
        cell = ws.cell(row=header_row_idx, column=col_idx, value=col_mappings.get(col_name, col_name))
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = cell_border

    ws.row_dimensions[header_row_idx].height = 22

    # Data rows
    totals: dict[str, Decimal] = {c: Decimal(0) for c in totals_cols}
    alt_fill = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")

    for r_offset, row in enumerate(rows, start=1):
        r_idx = header_row_idx + r_offset
        for col_idx, col_name in enumerate(col_names, start=1):
            val = row.get(col_name)
            cell = ws.cell(row=r_idx, column=col_idx, value=val)
            cell.border = cell_border
            if r_offset % 2 == 0:
                cell.fill = alt_fill

            if col_name in currency_cols and isinstance(val, NUMBERS):
                cell.number_format = "$#,##0.00"
                cell.alignment = Alignment(horizontal="right")
            elif col_name in date_cols:
                cell.number_format = "yyyy-mm-dd"
                cell.alignment = Alignment(horizontal="center")
            elif isinstance(val, NUMBERS):
                cell.number_format = "#,##0.##"
                cell.alignment = Alignment(horizontal="right")

            if col_name in totals_cols and isinstance(val, NUMBERS):
                totals[col_name] += Decimal(str(val))

    last_data_row = header_row_idx + len(rows)

    # Totals row
    if totals_cols and rows:
        totals_row_idx = last_data_row + 1
        total_font = Font(name="Calibri", size=10, bold=True, color="0F172A")
        total_fill = PatternFill(start_color="E2E8F0", end_color="E2E8F0", fill_type="solid")
        total_border = Border(
            top=Side(border_style="thin", color="334155"),
            bottom=Side(border_style="double", color="334155"),
        )
        for col_idx, col_name in enumerate(col_names, start=1):
            cell = ws.cell(row=totals_row_idx, column=col_idx)
            cell.font = total_font
            cell.fill = total_fill
            cell.border = total_border
            if col_idx == 1:
                cell.value = "TOTAL"
            elif col_name in totals_cols:
                cell.value = totals[col_name]
                cell.number_format = "$#,##0.00" if col_name in currency_cols else "#,##0.##"
                cell.alignment = Alignment(horizontal="right")

    # Footer note
    footer_row = last_data_row + (3 if totals_cols and rows else 2)
    ws.cell(row=footer_row, column=1, value=footer).font = Font(size=9, italic=True, color="64748B")

    # Freeze panes & auto-filter
    ws.freeze_panes = f"A{header_row_idx + 1}"
    if col_names:
        last_col_letter = get_column_letter(len(col_names))
        ws.auto_filter.ref = f"A{header_row_idx}:{last_col_letter}{max(header_row_idx, last_data_row)}"

    # Column width optimization
    for col_idx, col_name in enumerate(col_names, start=1):
        header_len = len(str(col_mappings.get(col_name, col_name)))
        max_len = header_len
        for row in rows[:200]:
            val_str = str(row.get(col_name) or "")
            if len(val_str) > max_len:
                max_len = len(val_str)
        ws.column_dimensions[get_column_letter(col_idx)].width = min(max(max_len + 4, 12), 45)

    # Metadata sheet
    meta_ws = wb.create_sheet(title="Metadata")
    meta_rows = [
        ("Report Name", report_name),
        ("Title", title),
        ("Generated At", generated_at),
        ("Total Rows", len(rows)),
        ("Parameters", str(parameters or {})),
    ]
    for idx, (k, v) in enumerate(meta_rows, start=1):
        c1 = meta_ws.cell(row=idx, column=1, value=k)
        c1.font = Font(bold=True)
        meta_ws.cell(row=idx, column=2, value=v)
    meta_ws.column_dimensions["A"].width = 20
    meta_ws.column_dimensions["B"].width = 60

    # Data, titles and parameters come from users or source systems: never let them become formulas.
    # The workbook's own totals are numbers, so no legitimate cell here is a formula.
    for sheet in wb.worksheets:
        for sheet_row in sheet.iter_rows():
            for cell in sheet_row:
                if is_formula_like(cell.value):
                    cell.data_type = "s"

    wb.save(output_path)
    return output_path
