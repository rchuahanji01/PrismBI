from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from app.models.report import OutputFormat


class QueryPreviewRequest(BaseModel):
    connection_id: int
    sql_query: str = Field(..., min_length=1)
    parameters: dict[str, Any] = Field(default_factory=dict)
    limit: int = Field(default=100, ge=1, le=500)


class QueryPreviewResponse(BaseModel):
    columns: list[dict[str, str]]
    rows: list[dict[str, Any]]
    row_count: int
    truncated: bool
    execution_ms: float
    detected_parameters: list[str]


class ReportDefinitionCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=160)
    description: str | None = None
    connection_id: int
    sql_query: str = Field(..., min_length=1)
    parameters_schema: list[dict[str, Any]] | None = None
    default_format: OutputFormat = OutputFormat.EXCEL
    template_config: dict[str, Any] | None = None
    validation_rules: list[dict[str, Any]] | None = None
    requires_approval: bool = False


class ReportDefinitionUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=160)
    description: str | None = None
    connection_id: int | None = None
    sql_query: str | None = None
    parameters_schema: list[dict[str, Any]] | None = None
    default_format: OutputFormat | None = None
    template_config: dict[str, Any] | None = None
    validation_rules: list[dict[str, Any]] | None = None
    requires_approval: bool | None = None
    is_active: bool | None = None


class ReportDefinitionResponse(BaseModel):
    id: int
    name: str
    description: str | None
    connection_id: int
    sql_query: str
    parameters_schema: list[dict[str, Any]] | None
    default_format: OutputFormat
    template_config: dict[str, Any] | None
    validation_rules: list[dict[str, Any]] | None
    requires_approval: bool
    current_version: int
    is_active: bool
    created_by_id: int | None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ReportVersionResponse(BaseModel):
    id: int
    report_id: int
    version: int
    sql_query: str
    parameters_schema: list[dict[str, Any]] | None
    template_config: dict[str, Any] | None
    validation_rules: list[dict[str, Any]] | None
    created_by_id: int | None
    created_at: datetime

    model_config = {"from_attributes": True}


class ReportRunViewRequest(BaseModel):
    parameters: dict[str, Any] = Field(default_factory=dict)
    limit: int = Field(default=500, ge=1, le=2000)


class NumericColumnStats(BaseModel):
    sum: float
    avg: float
    min: float
    max: float


class ReportRunViewResponse(BaseModel):
    report: ReportDefinitionResponse
    columns: list[dict[str, str]]
    rows: list[dict[str, Any]]
    row_count: int
    truncated: bool
    execution_ms: float
    numeric_summary: dict[str, NumericColumnStats]


class ReportShareCreate(BaseModel):
    shared_with_user_id: int | None = None
    shared_with_role: str | None = None
    permission: str = "VIEW"
    generate_link: bool = False
    expires_hours: int | None = Field(default=None, ge=1, le=8760)


class ReportShareResponse(BaseModel):
    id: int
    report_id: int
    shared_with_user_id: int | None
    shared_with_username: str | None = None
    shared_with_role: str | None
    permission: str
    share_token: str | None
    expires_at: datetime | None
    created_at: datetime

    model_config = {"from_attributes": True}
