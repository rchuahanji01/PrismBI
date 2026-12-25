"""Read-only SQL guard.

This is a defence-in-depth filter. The security boundary is the database account
used by the connection, which must hold SELECT privileges only.
"""
import re

import sqlglot
import sqlparse
from sqlglot import exp
from sqlglot.errors import SqlglotError

DIALECTS = {"POSTGRESQL": "postgres", "MYSQL": "mysql", "MSSQL": "tsql", "ORACLE": "oracle"}

# Functions that read files, reach the network, change server state or stall a session.
FORBIDDEN_FUNCTION_PREFIXES = (
    "pg_read", "pg_ls", "pg_stat_file", "pg_sleep", "pg_terminate", "pg_cancel", "pg_reload",
    "pg_rotate", "pg_advisory", "pg_try_advisory", "pg_notify", "pg_switch", "pg_create",
    "pg_drop", "pg_logical", "dblink", "lo_", "set_config", "query_to_xml", "table_to_xml",
    "schema_to_xml", "database_to_xml", "nextval", "setval", "load_file", "load_extension",
    "sleep", "benchmark", "get_lock", "release_lock", "openrowset", "opendatasource",
    "openquery", "openxml", "xp_", "sp_", "dbms_", "utl_", "httpuritype",
)

# Catalog objects that expose credentials or server internals.
FORBIDDEN_TABLES = {
    "pg_authid", "pg_shadow", "pg_user_mapping", "pg_user_mappings", "pg_largeobject",
    "pg_hba_file_rules", "pg_file_settings", "pg_settings", "sql_logins",
}
FORBIDDEN_SCHEMAS = {"mysql", "sys", "performance_schema"}

FORBIDDEN_NODES = tuple(
    getattr(exp, name)
    for name in (
        "Insert", "Update", "Delete", "Merge", "Create", "Drop", "Alter", "AlterTable",
        "TruncateTable", "Command", "Into", "Lock", "Copy", "Grant", "Revoke", "Set",
        "Use", "Transaction", "Commit", "Rollback", "Pragma", "LoadData", "Kill",
    )
    if hasattr(exp, name)
)

# String literals and quoted identifiers are matched first so ':x' inside them is left alone.
_PARAM_RE = re.compile(r"""('(?:[^']|'')*'|"(?:[^"]|"")*")|(?<!:):([a-zA-Z_][a-zA-Z0-9_]*)""")


class SQLPolicyViolation(ValueError):
    """Raised when a SQL query violates the strict read-only policy."""


def _function_name(node: exp.Func) -> str:
    if isinstance(node, exp.Anonymous):
        return str(node.this).lower()
    return node.sql_name().lower()


def validate_read_only_sql(sql: str, db_type: str | None = None) -> str:
    """Validate a single read-only query and return it without comments or a trailing ';'.

    Fails closed: anything the parser cannot understand is rejected.
    """
    if not sql or not sql.strip():
        raise SQLPolicyViolation("SQL query cannot be empty.")
    if "/*!" in sql:
        raise SQLPolicyViolation("Executable comments are not permitted.")

    cleaned = sqlparse.format(sql, strip_comments=True).strip().rstrip(";").strip()
    if not cleaned:
        raise SQLPolicyViolation("SQL query cannot contain only comments.")

    dialect = DIALECTS.get(getattr(db_type, "value", db_type) or "POSTGRESQL", "postgres")
    probe = _PARAM_RE.sub(lambda m: m.group(1) or "NULL", cleaned)
    try:
        statements = [s for s in sqlglot.parse(probe, read=dialect) if s is not None]
    except SqlglotError as exc:
        raise SQLPolicyViolation("SQL could not be parsed, so it was rejected.") from exc

    if len(statements) != 1:
        raise SQLPolicyViolation("Multiple SQL statements are not permitted.")
    tree = statements[0]
    if not isinstance(tree, exp.Query):
        raise SQLPolicyViolation("Only SELECT or WITH queries are permitted.")

    for node in tree.walk():
        if isinstance(node, FORBIDDEN_NODES):
            raise SQLPolicyViolation(f"Forbidden SQL construct: {type(node).__name__.upper()}")
        if isinstance(node, exp.Select) and (node.args.get("into") or node.args.get("locks")):
            raise SQLPolicyViolation("SELECT ... INTO and row locking clauses are not permitted.")
        if isinstance(node, exp.Func):
            name = _function_name(node)
            if name.startswith(FORBIDDEN_FUNCTION_PREFIXES):
                raise SQLPolicyViolation(f"Function is not permitted: {name}")
        if isinstance(node, exp.Table):
            # Oracle/T-SQL package calls such as utl_http.request parse as dotted names.
            parts = [p.lower() for p in (node.catalog, node.db, node.name) if p]
            if node.name.lower() in FORBIDDEN_TABLES or (node.db or "").lower() in FORBIDDEN_SCHEMAS:
                raise SQLPolicyViolation(f"Access to system object is not permitted: {'.'.join(parts)}")
        if isinstance(node, (exp.Column, exp.Dot)):
            head = node.sql().split(".")[0].strip('"[]`').lower()
            if head.startswith(("dbms_", "utl_")):
                raise SQLPolicyViolation("Database package calls are not permitted.")

    return cleaned


def extract_sql_parameters(sql: str) -> list[str]:
    """Extract named parameters (:name), ignoring ::casts and quoted text."""
    seen: list[str] = []
    for match in _PARAM_RE.finditer(sql):
        name = match.group(2)
        if name and name not in seen:
            seen.append(name)
    return seen
