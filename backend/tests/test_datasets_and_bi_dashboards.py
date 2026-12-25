import io

import openpyxl
from fastapi.testclient import TestClient

from tests.conftest import get_auth_headers


def _make_two_sheet_workbook() -> bytes:
    wb = openpyxl.Workbook()
    ws1 = wb.active
    ws1.title = "Balances"
    ws1.append(["Branch", "Balance"])
    ws1.append(["BR001", 100000])
    ws1.append(["BR002", 250000])

    ws2 = wb.create_sheet("Transactions")
    ws2.append(["TxnId", "Amount"])
    ws2.append(["T1", 5000])
    ws2.append(["T2", 12000])

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_excel_inspect_and_whole_workbook_upload(client: TestClient) -> None:
    headers = get_auth_headers(client, "admin", "Admin@BankFlow2026")
    xlsx_bytes = _make_two_sheet_workbook()

    # Inspect workbook sheets
    inspect_res = client.post(
        "/api/v1/datasets/inspect",
        headers=headers,
        files={"file": ("treasury.xlsx", xlsx_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert inspect_res.status_code == 200
    sheets = inspect_res.json()["sheets"]
    assert len(sheets) == 2
    assert sheets[0]["sheet_name"] == "Balances"
    assert sheets[1]["sheet_name"] == "Transactions"

    # Upload whole workbook (ALL_SHEETS)
    upload_res = client.post(
        "/api/v1/datasets/upload",
        headers=headers,
        data={"dataset_name": "Treasury Pack", "import_mode": "ALL_SHEETS", "create_report": "true"},
        files={"file": ("treasury.xlsx", xlsx_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert upload_res.status_code == 201
    created = upload_res.json()
    assert len(created) == 2
    assert all(d["report_id"] is not None for d in created)


def test_bi_dashboard_crud(client: TestClient) -> None:
    headers = get_auth_headers(client, "admin", "Admin@BankFlow2026")

    create_res = client.post(
        "/api/v1/dashboards",
        headers=headers,
        json={
            "name": "Executive MIS Board",
            "description": "Test Power BI board",
            "widgets": [
                {
                    "id": "w1",
                    "title": "Total Balance",
                    "report_id": 1,
                    "widget_type": "KPI_CARD",
                    "col_span": 4,
                    "height_px": 140,
                    "y_key": "current_balance",
                    "aggregation": "SUM",
                    "value_format": "CURRENCY",
                    "color": "#1e40af",
                }
            ],
        },
    )
    assert create_res.status_code == 201
    dash_id = create_res.json()["id"]

    list_res = client.get("/api/v1/dashboards", headers=headers)
    assert list_res.status_code == 200
    assert any(d["id"] == dash_id for d in list_res.json())
