import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.core.config import get_settings
from app.models.report import OutputFormat
from app.reporting.csv_generator import generate_csv_report
from app.reporting.excel_generator import generate_excel_report
from app.reporting.pdf_generator import generate_pdf_report


def sanitize_filename(name: str) -> str:
    """Sanitize a filename to prevent path traversal and invalid characters."""
    cleaned = re.sub(r"[^a-zA-Z0-9._-]+", "_", name).strip("._")
    return cleaned or "report"


def safe_resolve_report_path(file_path: str) -> Path:
    """Ensure a report file path resolves strictly inside REPORT_STORAGE_DIR."""
    storage_root = Path(get_settings().REPORT_STORAGE_DIR).resolve()
    target = Path(file_path).resolve()
    if storage_root not in target.parents and target != storage_root:
        raise ValueError("Invalid report file path: path traversal detected")
    return target


def generate_report_file(
    *,
    execution_id: int,
    report_name: str,
    output_format: OutputFormat,
    columns: list[dict[str, str]],
    rows: list[dict[str, Any]],
    template_config: dict[str, Any] | None = None,
    parameters: dict[str, Any] | None = None,
) -> tuple[Path, str, int]:
    """Generate the requested report format and return (file_path, file_name, file_size_bytes)."""
    storage_root = Path(get_settings().REPORT_STORAGE_DIR).resolve()
    storage_root.mkdir(parents=True, exist_ok=True)

    ext_map = {
        OutputFormat.EXCEL: "xlsx",
        OutputFormat.PDF: "pdf",
        OutputFormat.CSV: "csv",
    }
    ext = ext_map[output_format]
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    safe_base = sanitize_filename(report_name.lower())
    file_name = f"{safe_base}_exec{execution_id}_{ts}.{ext}"
    output_path = (storage_root / file_name).resolve()

    if output_format == OutputFormat.EXCEL:
        generate_excel_report(
            output_path=output_path,
            report_name=report_name,
            columns=columns,
            rows=rows,
            template_config=template_config,
            parameters=parameters,
        )
    elif output_format == OutputFormat.PDF:
        generate_pdf_report(
            output_path=output_path,
            report_name=report_name,
            columns=columns,
            rows=rows,
            template_config=template_config,
        )
    elif output_format == OutputFormat.CSV:
        generate_csv_report(
            output_path=output_path,
            columns=columns,
            rows=rows,
            template_config=template_config,
        )
    else:
        raise ValueError(f"Unsupported output format: {output_format}")

    size_bytes = output_path.stat().st_size
    return output_path, file_name, size_bytes
