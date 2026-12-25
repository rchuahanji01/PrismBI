import pytest
from fastapi.testclient import TestClient

from app.security.sql_policy import SQLPolicyViolation, extract_sql_parameters, validate_read_only_sql
from tests.conftest import get_auth_headers


@pytest.mark.parametrize(
    "valid_sql",
    [
        "SELECT id, name FROM accounts WHERE status = :status",
        "WITH cte AS (SELECT * FROM transactions) SELECT * FROM cte",
        "/* comment */ SELECT 1",
    ],
)
def test_sql_policy_allows_read_only(valid_sql: str) -> None:
    cleaned = validate_read_only_sql(valid_sql)
    assert cleaned


@pytest.mark.parametrize(
    "forbidden_sql",
    [
        "INSERT INTO accounts VALUES (1, 'x')",
        "UPDATE accounts SET balance = 0",
        "DELETE FROM accounts",
        "DROP TABLE accounts",
        "ALTER TABLE accounts ADD COLUMN x INT",
        "CREATE TABLE evil (id INT)",
        "TRUNCATE TABLE accounts",
        "EXEC sp_who",
        "SELECT 1; DROP TABLE accounts",
        "SELECT * FROM accounts INTO OUTFILE '/tmp/out.csv'",
    ],
)
def test_sql_policy_rejects_mutations_and_multi_statements(forbidden_sql: str) -> None:
    with pytest.raises(SQLPolicyViolation):
        validate_read_only_sql(forbidden_sql)


def test_extract_sql_parameters() -> None:
    sql = "SELECT * FROM txns WHERE status = :status AND amount > :min_amount AND created_at::date >= :start_date AND note != ':ignored'"
    params = extract_sql_parameters(sql)
    assert params == ["status", "min_amount", "start_date"]


def test_connection_crud_hides_password(client: TestClient) -> None:
    headers = get_auth_headers(client, "admin", "Admin@BankFlow2026")
    create_res = client.post(
        "/api/v1/connections",
        headers=headers,
        json={
            "name": "Test Oracle Core",
            "db_type": "ORACLE",
            "host": "oracle.internal.local",
            "port": 1521,
            "database_name": "ORCLPDB1",
            "username": "ro_reporting",
            "password": "SuperSecretPassword123!",
        },
    )
    assert create_res.status_code == 201
    data = create_res.json()
    assert "password" not in data
    assert "encrypted_password" not in data
    assert data["name"] == "Test Oracle Core"

    list_res = client.get("/api/v1/connections", headers=headers)
    assert list_res.status_code == 200
    assert any(c["name"] == "Test Oracle Core" for c in list_res.json())
