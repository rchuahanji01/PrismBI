from fastapi.testclient import TestClient

from tests.conftest import get_auth_headers


def test_report_sharing_role_and_token(client: TestClient) -> None:
    admin_headers = get_auth_headers(client, "admin", "Admin@BankFlow2026")

    # Ensure a connection and report exist
    conn_res = client.post(
        "/api/v1/connections",
        headers=admin_headers,
        json={
            "name": "Share Test PG",
            "db_type": "POSTGRESQL",
            "host": "localhost",
            "port": 5432,
            "database_name": "bankflow",
            "username": "ro",
            "password": "secret",
        },
    )
    assert conn_res.status_code == 201
    conn_id = conn_res.json()["id"]

    rep_res = client.post(
        "/api/v1/reports",
        headers=admin_headers,
        json={
            "name": "Shared Liquidity Dashboard",
            "connection_id": conn_id,
            "sql_query": "SELECT 1 AS branch_count, 50000 AS total_balance",
            "default_format": "EXCEL",
        },
    )
    assert rep_res.status_code == 201
    report_id = rep_res.json()["id"]

    # Share with REPORT_VIEWER role
    role_share = client.post(
        f"/api/v1/reports/{report_id}/shares",
        headers=admin_headers,
        json={"shared_with_role": "REPORT_VIEWER", "permission": "VIEW"},
    )
    assert role_share.status_code == 201
    assert role_share.json()["shared_with_role"] == "REPORT_VIEWER"

    # Generate share link
    link_share = client.post(
        f"/api/v1/reports/{report_id}/shares",
        headers=admin_headers,
        json={"generate_link": True, "permission": "VIEW", "expires_hours": 24},
    )
    assert link_share.status_code == 201
    token = link_share.json()["share_token"]
    assert token

    # List shares
    list_shares = client.get(f"/api/v1/reports/{report_id}/shares", headers=admin_headers)
    assert list_shares.status_code == 200
    assert len(list_shares.json()) >= 2

    # Revoke share
    share_id = role_share.json()["id"]
    del_res = client.delete(f"/api/v1/reports/{report_id}/shares/{share_id}", headers=admin_headers)
    assert del_res.status_code == 204
