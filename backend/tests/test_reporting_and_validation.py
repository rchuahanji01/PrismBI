from pathlib import Path

import openpyxl
import pytest

from app.core.config import get_settings
from app.models.report import OutputFormat
from app.reporting.service import generate_report_file, safe_resolve_report_path
from app.validation.engine import run_validation_rules


def test_generate_excel_pdf_csv_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("REPORT_STORAGE_DIR", str(tmp_path))
    get_settings.cache_clear()

    columns = [{"name": "account_id", "type": "str"}, {"name": "balance", "type": "float"}]
    rows = [
        {"account_id": "ACC-1", "balance": 12500.50},
        {"account_id": "ACC-2", "balance": 8400.00},
    ]
    cfg = {
        "title": "Test Balance Report",
        "currency_columns": ["balance"],
        "totals_columns": ["balance"],
        "pdf_orientation": "portrait",
    }

    # Excel
    xlsx_path, xlsx_name, xlsx_size = generate_report_file(
        execution_id=101,
        report_name="Balance Summary",
        output_format=OutputFormat.EXCEL,
        columns=columns,
        rows=rows,
        template_config=cfg,
    )
    assert xlsx_path.exists()
    assert xlsx_size > 0
    assert xlsx_name.endswith(".xlsx")
    wb = openpyxl.load_workbook(xlsx_path)
    assert "Report Data" in wb.sheetnames
    assert "Metadata" in wb.sheetnames

    # PDF
    pdf_path, pdf_name, pdf_size = generate_report_file(
        execution_id=102,
        report_name="Balance Summary",
        output_format=OutputFormat.PDF,
        columns=columns,
        rows=rows,
        template_config=cfg,
    )
    assert pdf_path.exists()
    assert pdf_size > 0
    assert pdf_name.endswith(".pdf")
    assert pdf_path.read_bytes().startswith(b"%PDF")

    # CSV
    csv_path, csv_name, csv_size = generate_report_file(
        execution_id=103,
        report_name="Balance Summary",
        output_format=OutputFormat.CSV,
        columns=columns,
        rows=rows,
        template_config=cfg,
    )
    assert csv_path.exists()
    assert csv_size > 0
    assert csv_name.endswith(".csv")
    get_settings.cache_clear()


def test_path_traversal_blocked(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("REPORT_STORAGE_DIR", str(tmp_path))
    get_settings.cache_clear()
    with pytest.raises(ValueError, match="path traversal"):
        safe_resolve_report_path("/etc/passwd")
    get_settings.cache_clear()


def test_validation_rules_engine() -> None:
    columns = [{"name": "id", "type": "int"}, {"name": "amount", "type": "float"}]
    rows = [
        {"id": 1, "amount": 100.0},
        {"id": 2, "amount": 200.0},
    ]
    res = run_validation_rules(
        [
            {"type": "NOT_EMPTY"},
            {"type": "MIN_ROWS", "value": 2},
            {"type": "NOT_NULL", "column": "id"},
            {"type": "NO_DUPLICATES", "column": "id"},
            {"type": "REQUIRED_COLUMNS", "columns": ["id", "amount"]},
            {"type": "TOTAL_AMOUNT", "column": "amount", "min": 250, "max": 350},
            {"type": "RECONCILIATION", "left_column": "amount", "expected_total": 300.0, "tolerance": 0.01},
        ],
        columns,
        rows,
    )
    assert res["passed"] is True
    assert len(res["checks"]) == 7

    fail_res = run_validation_rules(
        [{"type": "NO_DUPLICATES", "column": "id"}],
        columns,
        [{"id": 1, "amount": 10}, {"id": 1, "amount": 20}],
    )
    assert fail_res["passed"] is False
