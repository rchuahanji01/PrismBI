from dataclasses import dataclass
from typing import Any


@dataclass
class QueryExecutionResult:
    columns: list[dict[str, str]]
    rows: list[dict[str, Any]]
    row_count: int
    truncated: bool
    execution_ms: float


@dataclass
class SchemaColumnInfo:
    name: str
    data_type: str
    nullable: bool


@dataclass
class SchemaTableInfo:
    schema_name: str
    table_name: str
    columns: list[SchemaColumnInfo]
