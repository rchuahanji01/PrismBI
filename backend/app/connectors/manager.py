import time
from typing import Any
from urllib.parse import quote_plus

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Engine, make_url

from app.connectors.base import QueryExecutionResult, SchemaColumnInfo, SchemaTableInfo
from app.core.config import get_settings
from app.models.connection import DatabaseConnection, DatabaseType
from app.security.encryption import decrypt_secret
from app.security.sql_policy import validate_read_only_sql


def build_sqlalchemy_url(
    db_type: DatabaseType,
    host: str,
    port: int,
    database_name: str,
    username: str,
    password: str,
    ssl_mode: str | None = None,
) -> str:
    user_enc = quote_plus(username)
    pass_enc = quote_plus(password)
    if db_type == DatabaseType.POSTGRESQL:
        return f"postgresql+psycopg://{user_enc}:{pass_enc}@{host}:{port}/{database_name}"
    if db_type == DatabaseType.MYSQL:
        return f"mysql+pymysql://{user_enc}:{pass_enc}@{host}:{port}/{database_name}"
    if db_type == DatabaseType.MSSQL:
        driver = quote_plus("ODBC Driver 18 for SQL Server")
        trust = "yes" if ssl_mode == "trust" else "no"
        return f"mssql+pyodbc://{user_enc}:{pass_enc}@{host}:{port}/{database_name}?driver={driver}&TrustServerCertificate={trust}"
    if db_type == DatabaseType.ORACLE:
        return f"oracle+oracledb://{user_enc}:{pass_enc}@{host}:{port}/?service_name={quote_plus(database_name)}"
    raise ValueError(f"Unsupported database type: {db_type}")


class ForbiddenConnection(ValueError):
    """The connection would run report SQL as the application database owner."""


def uses_application_owner(database_name: str, username: str) -> bool:
    app_url = make_url(get_settings().DATABASE_URL)
    return bool(app_url.username) and username == app_url.username and database_name == app_url.database


def create_external_engine(
    conn: DatabaseConnection,
    timeout_seconds: int | None = None,
) -> Engine:
    settings = get_settings()
    timeout = timeout_seconds or settings.QUERY_TIMEOUT_SECONDS
    if conn.db_type == DatabaseType.POSTGRESQL and uses_application_owner(conn.database_name, conn.username):
        raise ForbiddenConnection(
            "This connection uses the PrismBI application database owner. Use a read-only account."
        )
    password = decrypt_secret(conn.encrypted_password)
    url = build_sqlalchemy_url(
        db_type=conn.db_type,
        host=conn.host,
        port=conn.port,
        database_name=conn.database_name,
        username=conn.username,
        password=password,
        ssl_mode=conn.ssl_mode,
    )
    connect_args: dict[str, Any] = {}
    if conn.db_type == DatabaseType.POSTGRESQL:
        connect_args = {"connect_timeout": 10, "options": f"-c statement_timeout={timeout * 1000}"}
    elif conn.db_type == DatabaseType.MYSQL:
        connect_args = {"connect_timeout": 10, "read_timeout": timeout}
    elif conn.db_type == DatabaseType.MSSQL:
        connect_args = {"timeout": timeout}

    return create_engine(url, pool_pre_ping=True, connect_args=connect_args)


def test_connection(conn: DatabaseConnection) -> tuple[bool, str | None]:
    engine = create_external_engine(conn, timeout_seconds=10)
    try:
        with engine.connect() as db_conn:
            if conn.db_type == DatabaseType.ORACLE:
                db_conn.execute(text("SELECT 1 FROM DUAL"))
            else:
                db_conn.execute(text("SELECT 1"))
        return True, None
    except Exception as exc:
        message = str(exc)
        secret = decrypt_secret(conn.encrypted_password)
        if secret:
            message = message.replace(secret, "***").replace(quote_plus(secret), "***")
        return False, message[:500]
    finally:
        engine.dispose()


def discover_schema(conn: DatabaseConnection) -> list[SchemaTableInfo]:
    engine = create_external_engine(conn, timeout_seconds=15)
    tables: list[SchemaTableInfo] = []
    try:
        inspector = inspect(engine)
        if conn.db_type == DatabaseType.POSTGRESQL:
            schemas = [s for s in inspector.get_schema_names() if s not in ("pg_catalog", "information_schema", "pg_toast")]
        else:
            schemas = [None]

        for schema in schemas:
            table_names = inspector.get_table_names(schema=schema)
            for table_name in table_names[:100]:
                # Skip internal PrismBI metadata tables when browsing local Postgres
                if schema == "public" and table_name in {
                    "users",
                    "audit_logs",
                    "database_connections",
                    "report_definitions",
                    "report_template_versions",
                    "report_schedules",
                    "report_executions",
                    "approval_requests",
                    "delivery_configs",
                    "delivery_logs",
                }:
                    continue
                cols = inspector.get_columns(table_name, schema=schema)
                col_infos = [
                    SchemaColumnInfo(
                        name=c["name"],
                        data_type=str(c["type"]),
                        nullable=bool(c.get("nullable", True)),
                    )
                    for c in cols
                ]
                tables.append(
                    SchemaTableInfo(
                        schema_name=schema or conn.database_name,
                        table_name=table_name,
                        columns=col_infos,
                    )
                )
        return tables
    finally:
        engine.dispose()


def execute_read_only_query(
    conn: DatabaseConnection,
    sql_query: str,
    parameters: dict[str, Any] | None = None,
    max_rows: int | None = None,
    timeout_seconds: int | None = None,
    preserve_decimals: bool = False,
) -> QueryExecutionResult:
    settings = get_settings()
    limit = max_rows or settings.MAX_PREVIEW_ROWS
    clean_sql = validate_read_only_sql(sql_query, conn.db_type)

    engine = create_external_engine(conn, timeout_seconds=timeout_seconds)
    start = time.perf_counter()
    try:
        with engine.connect() as db_conn:
            # SQL Server has no read-only transaction; its account privileges are the only barrier.
            # The connection is never committed: leaving the block rolls back.
            if conn.db_type in (DatabaseType.POSTGRESQL, DatabaseType.MYSQL, DatabaseType.ORACLE):
                db_conn.execute(text("SET TRANSACTION READ ONLY"))
            result = db_conn.execute(text(clean_sql), parameters or {})
            keys = list(result.keys())
            fetched = result.fetchmany(limit + 1)
            truncated = len(fetched) > limit
            rows_slice = fetched[:limit]

            rows: list[dict[str, Any]] = []
            for row in rows_slice:
                row_dict = {}
                for idx, col_name in enumerate(keys):
                    val = row[idx]
                    # Convert non-JSON-native types (Decimal, date, datetime) cleanly for API/JSON
                    if hasattr(val, "isoformat"):
                        row_dict[col_name] = val.isoformat()
                    elif type(val).__name__ == "Decimal" and not preserve_decimals:
                        row_dict[col_name] = float(val)
                    else:
                        row_dict[col_name] = val
                rows.append(row_dict)

            columns = [{"name": k, "type": _infer_col_type(rows, k)} for k in keys]
            elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
            return QueryExecutionResult(
                columns=columns,
                rows=rows,
                row_count=len(rows),
                truncated=truncated,
                execution_ms=elapsed_ms,
            )
    finally:
        engine.dispose()


def _infer_col_type(rows: list[dict[str, Any]], key: str) -> str:
    for r in rows:
        v = r.get(key)
        if v is not None:
            return type(v).__name__
    return "string"
