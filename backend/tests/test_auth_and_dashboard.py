from fastapi.testclient import TestClient

from tests.conftest import get_auth_headers


def test_health_endpoint(client: TestClient) -> None:
    res = client.get("/health")
    assert res.status_code == 200
    assert res.json()["status"] == "healthy"


def test_admin_login_and_me(client: TestClient) -> None:
    headers = get_auth_headers(client, "admin", "Admin@BankFlow2026")
    res = client.get("/api/v1/auth/me", headers=headers)
    assert res.status_code == 200
    data = res.json()
    assert data["username"] == "admin"
    assert data["role"] == "ADMIN"


def test_invalid_login_rejected(client: TestClient) -> None:
    res = client.post("/api/v1/auth/login", json={"username": "admin", "password": "wrong-password"})
    assert res.status_code == 401


def test_rbac_user_creation_and_viewer_restriction(client: TestClient) -> None:
    admin_headers = get_auth_headers(client, "admin", "Admin@BankFlow2026")

    # Create viewer
    res = client.post(
        "/api/v1/users",
        headers=admin_headers,
        json={
            "username": "viewer1",
            "email": "viewer1@bankflow.local",
            "full_name": "Viewer One",
            "password": "Viewer@Password1",
            "role": "REPORT_VIEWER",
        },
    )
    assert res.status_code == 201
    assert res.json()["role"] == "REPORT_VIEWER"

    # Viewer cannot list users
    viewer_headers = get_auth_headers(client, "viewer1", "Viewer@Password1")
    res_forbidden = client.get("/api/v1/users", headers=viewer_headers)
    assert res_forbidden.status_code == 403

    # Viewer can view dashboard
    res_dash = client.get("/api/v1/dashboard/summary", headers=viewer_headers)
    assert res_dash.status_code == 200
    summary = res_dash.json()
    assert "total_reports" in summary
    assert "daily_trend" in summary
