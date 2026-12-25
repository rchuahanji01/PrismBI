import re
from datetime import datetime, timezone

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.connectors.manager import uses_application_owner
from app.core.config import get_settings
from app.models.connection import DatabaseConnection, DatabaseType
from app.models.report import BIDashboard, OutputFormat, ReportDefinition, ReportTemplateVersion
from app.models.user import User, UserRole
from app.security.encryption import encrypt_secret
from app.security.password import hash_password
from app.services.versioning import snapshot_of


def seed_initial_data(db: Session) -> None:
    """Seed initial admin user, synthetic demo banking schema (PostgreSQL), and sample report."""
    settings = get_settings()

    admin = db.query(User).filter(User.username == settings.SEED_ADMIN_USERNAME).first()
    if not admin:
        admin = User(
            username=settings.SEED_ADMIN_USERNAME,
            email=settings.SEED_ADMIN_EMAIL,
            full_name="System Administrator",
            hashed_password=hash_password(settings.SEED_ADMIN_PASSWORD),
            role=UserRole.ADMIN,
            is_active=True,
        )
        db.add(admin)
        db.commit()
        db.refresh(admin)

    # Seed synthetic banking demo tables on PostgreSQL only
    if db.bind and db.bind.dialect.name == "postgresql":
        _seed_demo_banking_schema(db)
        _ensure_report_reader(db)
        _seed_sample_connection_and_report(db, admin)
        _move_builtin_connections_to_reader(db)
    backfill_report_versions(db)


def backfill_report_versions(db: Session) -> None:
    """Every report needs an immutable snapshot of its current version."""
    for report in db.query(ReportDefinition).all():
        snapshot = (
            db.query(ReportTemplateVersion)
            .filter_by(report_id=report.id, version=report.current_version)
            .first()
        )
        if not snapshot:
            db.add(snapshot_of(report, report.created_by_id))
        elif snapshot.connection_id is None:
            snapshot.connection_id = report.connection_id
    db.commit()


def _ensure_report_reader(db: Session) -> None:
    """Create a login role that can only SELECT from the report data schemas."""
    settings = get_settings()
    role = settings.REPORT_READER_USER
    if not re.fullmatch(r"[a-z_][a-z0-9_]{0,62}", role):
        raise ValueError("REPORT_READER_USER must be a simple lower-case identifier")
    exists = db.execute(text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": role}).scalar()
    # DDL cannot take bind parameters, so let the server quote the password literal.
    literal = db.execute(text("SELECT quote_literal(:p)"), {"p": settings.REPORT_READER_PASSWORD}).scalar()
    verb = "ALTER" if exists else "CREATE"
    db.connection().exec_driver_sql(
        f"{verb} ROLE {role} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD {literal}".replace("%", "%%")
    )
    db.execute(text(f"ALTER ROLE {role} SET default_transaction_read_only = on"))
    for schema in ("demo_banking", "uploaded_datasets"):
        db.execute(text(f"CREATE SCHEMA IF NOT EXISTS {schema}"))
        db.execute(text(f"GRANT USAGE ON SCHEMA {schema} TO {role}"))
        db.execute(text(f"GRANT SELECT ON ALL TABLES IN SCHEMA {schema} TO {role}"))
        db.execute(text(f"ALTER DEFAULT PRIVILEGES IN SCHEMA {schema} GRANT SELECT ON TABLES TO {role}"))
    db.commit()


def _move_builtin_connections_to_reader(db: Session) -> None:
    """Earlier releases pointed the built-in connections at the database owner."""
    settings = get_settings()
    builtin = ("Demo Core Banking (PostgreSQL)", "Uploaded Datasets (Local)")
    for conn in db.query(DatabaseConnection).filter(DatabaseConnection.name.in_(builtin)).all():
        if uses_application_owner(conn.database_name, conn.username):
            conn.username = settings.REPORT_READER_USER
            conn.encrypted_password = encrypt_secret(settings.REPORT_READER_PASSWORD)
        elif conn.username == settings.REPORT_READER_USER:
            conn.encrypted_password = encrypt_secret(settings.REPORT_READER_PASSWORD)
    db.commit()


def _seed_demo_banking_schema(db: Session) -> None:
    db.execute(text("CREATE SCHEMA IF NOT EXISTS demo_banking;"))
    db.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS demo_banking.branches (
                branch_code VARCHAR(16) PRIMARY KEY,
                branch_name VARCHAR(120) NOT NULL,
                region VARCHAR(64) NOT NULL,
                currency VARCHAR(3) NOT NULL DEFAULT 'USD'
            );
            """
        )
    )
    db.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS demo_banking.accounts (
                account_id VARCHAR(32) PRIMARY KEY,
                customer_name VARCHAR(128) NOT NULL,
                account_type VARCHAR(32) NOT NULL,
                branch_code VARCHAR(16) REFERENCES demo_banking.branches(branch_code),
                currency VARCHAR(3) NOT NULL DEFAULT 'USD',
                current_balance NUMERIC(18, 2) NOT NULL,
                status VARCHAR(24) NOT NULL,
                opened_date DATE NOT NULL
            );
            """
        )
    )
    db.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS demo_banking.transactions (
                txn_id VARCHAR(36) PRIMARY KEY,
                account_id VARCHAR(32) REFERENCES demo_banking.accounts(account_id),
                txn_date DATE NOT NULL,
                txn_type VARCHAR(24) NOT NULL,
                channel VARCHAR(32) NOT NULL,
                amount NUMERIC(18, 2) NOT NULL,
                currency VARCHAR(3) NOT NULL DEFAULT 'USD',
                status VARCHAR(24) NOT NULL,
                reference_no VARCHAR(64) NOT NULL
            );
            """
        )
    )

    branch_count = db.execute(text("SELECT COUNT(*) FROM demo_banking.branches")).scalar() or 0
    if branch_count == 0:
        db.execute(
            text(
                """
                INSERT INTO demo_banking.branches (branch_code, branch_name, region, currency) VALUES
                ('BR001', 'Headquarters Main', 'North', 'USD'),
                ('BR002', 'Financial District', 'East', 'USD'),
                ('BR003', 'Midtown Corporate', 'Central', 'USD'),
                ('BR004', 'Westside Retail', 'West', 'USD');
                """
            )
        )
        db.execute(
            text(
                """
                INSERT INTO demo_banking.accounts (account_id, customer_name, account_type, branch_code, currency, current_balance, status, opened_date) VALUES
                ('ACC-10001', 'Apex Manufacturing Ltd', 'CORPORATE_CHECKING', 'BR001', 'USD', 1425000.50, 'ACTIVE', '2023-01-15'),
                ('ACC-10002', 'Meridian Logistics Inc', 'CORPORATE_CHECKING', 'BR002', 'USD', 892340.00, 'ACTIVE', '2023-04-22'),
                ('ACC-10003', 'Summit Healthcare Group', 'TREASURY_SWEEP', 'BR001', 'USD', 3150780.75, 'ACTIVE', '2022-11-03'),
                ('ACC-10004', 'Horizon Retail Partners', 'COMMERCIAL_SAVINGS', 'BR003', 'USD', 415200.25, 'ACTIVE', '2024-02-10'),
                ('ACC-10005', 'Northstar Energy Corp', 'TREASURY_SWEEP', 'BR004', 'USD', 2780100.00, 'ACTIVE', '2021-08-19'),
                ('ACC-10006', 'Evergreen Foods LLC', 'CORPORATE_CHECKING', 'BR002', 'USD', 194500.80, 'DORMANT', '2023-09-30');
                """
            )
        )
        db.execute(
            text(
                """
                INSERT INTO demo_banking.transactions (txn_id, account_id, txn_date, txn_type, channel, amount, currency, status, reference_no) VALUES
                ('TXN-9001', 'ACC-10001', CURRENT_DATE - INTERVAL '2 days', 'WIRE_IN', 'SWIFT', 250000.00, 'USD', 'SETTLED', 'SWF-2026-88101'),
                ('TXN-9002', 'ACC-10001', CURRENT_DATE - INTERVAL '1 day', 'ACH_DEBIT', 'ACH', 42500.00, 'USD', 'SETTLED', 'ACH-2026-44102'),
                ('TXN-9003', 'ACC-10002', CURRENT_DATE - INTERVAL '1 day', 'WIRE_OUT', 'FEDWIRE', 118000.00, 'USD', 'SETTLED', 'FED-2026-19201'),
                ('TXN-9004', 'ACC-10003', CURRENT_DATE, 'WIRE_IN', 'SWIFT', 620000.00, 'USD', 'SETTLED', 'SWF-2026-88199'),
                ('TXN-9005', 'ACC-10004', CURRENT_DATE, 'ACH_CREDIT', 'ACH', 85400.50, 'USD', 'PENDING', 'ACH-2026-44210'),
                ('TXN-9006', 'ACC-10005', CURRENT_DATE, 'INTERNAL_TRANSFER', 'CORE', 150000.00, 'USD', 'SETTLED', 'INT-2026-77301'),
                ('TXN-9007', 'ACC-10006', CURRENT_DATE - INTERVAL '3 days', 'FEE_DEBIT', 'CORE', 45.00, 'USD', 'SETTLED', 'FEE-2026-00912');
                """
            )
        )
    db.commit()


def _seed_sample_connection_and_report(db: Session, admin: User) -> None:
    conn = db.query(DatabaseConnection).filter(DatabaseConnection.name == "Demo Core Banking (PostgreSQL)").first()
    if not conn:
        settings = get_settings()
        # Parse default local postgres credentials from env/settings
        conn = DatabaseConnection(
            name="Demo Core Banking (PostgreSQL)",
            description="Synthetic core banking demo schema (demo_banking) hosted in local PostgreSQL.",
            db_type=DatabaseType.POSTGRESQL,
            host="postgres",
            port=5432,
            database_name="bankflow",
            username=settings.REPORT_READER_USER,
            encrypted_password=encrypt_secret(settings.REPORT_READER_PASSWORD),
            is_read_only=True,
            status="CONNECTED",
            last_tested_at=datetime.now(timezone.utc),
            created_by_id=admin.id,
        )
        db.add(conn)
        db.commit()
        db.refresh(conn)

    sample_reports = [
        {
            "name": "Daily Branch Account & Balance Summary",
            "description": "Summary of active corporate accounts and current balances grouped by branch and region.",
            "sql_query": (
                "SELECT b.branch_code, b.branch_name, b.region, "
                "a.account_id, a.customer_name, a.account_type, a.currency, a.current_balance, a.status "
                "FROM demo_banking.accounts a "
                "JOIN demo_banking.branches b ON a.branch_code = b.branch_code "
                "WHERE a.status = :status "
                "ORDER BY a.current_balance DESC"
            ),
            "parameters_schema": [
                {"name": "status", "label": "Account Status", "type": "select", "options": ["ACTIVE", "DORMANT"], "default": "ACTIVE", "required": True}
            ],
            "default_format": OutputFormat.EXCEL,
            "template_config": {
                "title": "Daily Branch Account & Balance Summary",
                "subtitle": "Core Banking Operations — MIS Reporting",
                "footer": "Confidential — Internal Banking Operations Use Only",
                "currency_columns": ["current_balance"],
                "date_columns": [],
                "totals_columns": ["current_balance"],
                "pdf_orientation": "landscape",
                "chart_config": {"type": "bar", "x_key": "customer_name", "y_key": "current_balance", "title": "Balance by Corporate Customer"},
            },
            "validation_rules": [
                {"type": "NOT_EMPTY", "message": "Account balance dataset cannot be empty"},
                {"type": "MIN_ROWS", "value": 1},
            ],
            "requires_approval": False,
        },
        {
            "name": "High-Value Wire & ACH Transaction Monitor",
            "description": "Monitors settled and pending payment transactions above a configurable amount threshold.",
            "sql_query": (
                "SELECT t.txn_id, t.txn_date, t.txn_type, t.channel, a.customer_name, b.branch_name, t.amount, t.currency, t.status, t.reference_no "
                "FROM demo_banking.transactions t "
                "JOIN demo_banking.accounts a ON t.account_id = a.account_id "
                "JOIN demo_banking.branches b ON a.branch_code = b.branch_code "
                "WHERE t.amount >= :min_amount "
                "ORDER BY t.amount DESC"
            ),
            "parameters_schema": [
                {"name": "min_amount", "label": "Minimum Amount (USD)", "type": "number", "default": 10000, "required": True}
            ],
            "default_format": OutputFormat.PDF,
            "template_config": {
                "title": "High-Value Wire & ACH Transaction Monitor",
                "subtitle": "Treasury & Payment Operations Control",
                "footer": "Confidential — Risk & Compliance Review",
                "currency_columns": ["amount"],
                "date_columns": ["txn_date"],
                "totals_columns": ["amount"],
                "pdf_orientation": "landscape",
                "chart_config": {"type": "bar", "x_key": "channel", "y_key": "amount", "title": "Transaction Volume by Payment Channel"},
            },
            "validation_rules": [{"type": "NOT_EMPTY"}],
            "requires_approval": True,
        },
        {
            "name": "Branch Liquidity & Account Mix",
            "description": "Aggregated branch-level balance exposure and account counts across regions.",
            "sql_query": (
                "SELECT b.branch_code, b.branch_name, b.region, COUNT(a.account_id) AS account_count, "
                "SUM(a.current_balance) AS total_balance, AVG(a.current_balance) AS avg_balance "
                "FROM demo_banking.branches b "
                "LEFT JOIN demo_banking.accounts a ON b.branch_code = a.branch_code "
                "GROUP BY b.branch_code, b.branch_name, b.region "
                "ORDER BY total_balance DESC"
            ),
            "parameters_schema": [],
            "default_format": OutputFormat.EXCEL,
            "template_config": {
                "title": "Branch Liquidity & Account Mix",
                "subtitle": "Executive Treasury MIS",
                "footer": "Confidential — Internal Use Only",
                "currency_columns": ["total_balance", "avg_balance"],
                "totals_columns": ["total_balance", "account_count"],
                "pdf_orientation": "landscape",
                "chart_config": {"type": "pie", "x_key": "branch_name", "y_key": "total_balance", "title": "Liquidity Distribution by Branch"},
            },
            "validation_rules": [{"type": "NOT_EMPTY"}],
            "requires_approval": False,
        },
    ]

    for item in sample_reports:
        existing = db.query(ReportDefinition).filter(ReportDefinition.name == item["name"]).first()
        if not existing:
            rep = ReportDefinition(
                name=item["name"],
                description=item["description"],
                connection_id=conn.id,
                sql_query=item["sql_query"],
                parameters_schema=item["parameters_schema"],
                default_format=item["default_format"],
                template_config=item["template_config"],
                validation_rules=item["validation_rules"],
                requires_approval=item["requires_approval"],
                created_by_id=admin.id,
            )
            db.add(rep)
            db.flush()
    db.commit()

    # Seed an Executive Power BI-style Dashboard
    if not db.query(BIDashboard).filter(BIDashboard.name == "Executive Banking & Treasury BI").first():
        bal_rep = db.query(ReportDefinition).filter(ReportDefinition.name == "Daily Branch Account & Balance Summary").first()
        txn_rep = db.query(ReportDefinition).filter(ReportDefinition.name == "High-Value Wire & ACH Transaction Monitor").first()
        mix_rep = db.query(ReportDefinition).filter(ReportDefinition.name == "Branch Liquidity & Account Mix").first()
        if bal_rep and txn_rep and mix_rep:
            bi_dash = BIDashboard(
                name="Executive Banking & Treasury BI",
                description="Multi-widget executive dashboard with cross-filtering across balances, branch liquidity, and high-value payment flows.",
                global_filters=[
                    {"name": "status", "label": "Account Status", "type": "select", "options": ["ACTIVE", "DORMANT"], "default": "ACTIVE"},
                    {"name": "region", "label": "Region", "type": "multi_select"},
                    {"name": "branch_name", "label": "Branch", "type": "multi_select"},
                    {"name": "channel", "label": "Payment Channel", "type": "multi_select"},
                ],
                widgets=[
                    {
                        "id": "w-kpi-1",
                        "title": "Total Active Balance",
                        "subtitle": "Corporate & Treasury Accounts",
                        "report_id": bal_rep.id,
                        "widget_type": "KPI_CARD",
                        "col_span": 4,
                        "height_px": 140,
                        "y_key": "current_balance",
                        "aggregation": "SUM",
                        "value_format": "CURRENCY",
                        "color": "#1e40af",
                    },
                    {
                        "id": "w-kpi-2",
                        "title": "High-Value Payment Volume",
                        "subtitle": "SWIFT / FEDWIRE / ACH",
                        "report_id": txn_rep.id,
                        "widget_type": "KPI_CARD",
                        "col_span": 4,
                        "height_px": 140,
                        "y_key": "amount",
                        "aggregation": "SUM",
                        "value_format": "CURRENCY",
                        "color": "#0f766e",
                    },
                    {
                        "id": "w-kpi-3",
                        "title": "Monitored Accounts",
                        "subtitle": "Active Reporting Scope",
                        "report_id": bal_rep.id,
                        "widget_type": "KPI_CARD",
                        "col_span": 4,
                        "height_px": 140,
                        "y_key": "account_id",
                        "aggregation": "COUNT",
                        "value_format": "NUMBER",
                        "color": "#6d28d9",
                    },
                    {
                        "id": "w-chart-1",
                        "title": "Liquidity by Branch",
                        "subtitle": "Click a slice to cross-filter",
                        "report_id": mix_rep.id,
                        "widget_type": "DONUT_CHART",
                        "col_span": 6,
                        "height_px": 320,
                        "x_key": "branch_name",
                        "y_key": "total_balance",
                        "aggregation": "RAW",
                        "value_format": "CURRENCY",
                        "color": "#1e40af",
                    },
                    {
                        "id": "w-chart-2",
                        "title": "Balance by Corporate Customer",
                        "subtitle": "Click a bar to cross-filter",
                        "report_id": bal_rep.id,
                        "widget_type": "BAR_CHART",
                        "col_span": 6,
                        "height_px": 320,
                        "x_key": "customer_name",
                        "y_key": "current_balance",
                        "aggregation": "RAW",
                        "value_format": "CURRENCY",
                        "color": "#0f766e",
                    },
                    {
                        "id": "w-table-1",
                        "title": "High-Value Transactions Detail",
                        "subtitle": "Live operational ledger",
                        "report_id": txn_rep.id,
                        "widget_type": "DATA_TABLE",
                        "col_span": 12,
                        "height_px": 320,
                        "aggregation": "RAW",
                        "value_format": "CURRENCY",
                    },
                ],
                is_published=True,
                created_by_id=admin.id,
            )
            db.add(bi_dash)
            db.commit()
