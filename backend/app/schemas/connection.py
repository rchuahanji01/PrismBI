from datetime import datetime

from pydantic import BaseModel, Field

from app.models.connection import DatabaseType


class ConnectionCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=128)
    description: str | None = None
    db_type: DatabaseType
    host: str = Field(..., min_length=1, max_length=255)
    port: int = Field(..., ge=1, le=65535)
    database_name: str = Field(..., min_length=1, max_length=128)
    username: str = Field(..., min_length=1, max_length=128)
    password: str = Field(..., min_length=1)
    ssl_mode: str | None = None
    is_read_only: bool = True


class ConnectionUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=128)
    description: str | None = None
    db_type: DatabaseType | None = None
    host: str | None = Field(default=None, min_length=1, max_length=255)
    port: int | None = Field(default=None, ge=1, le=65535)
    database_name: str | None = Field(default=None, min_length=1, max_length=128)
    username: str | None = Field(default=None, min_length=1, max_length=128)
    password: str | None = None
    ssl_mode: str | None = None
    is_read_only: bool | None = None


class ConnectionResponse(BaseModel):
    id: int
    name: str
    description: str | None
    db_type: DatabaseType
    host: str
    port: int
    database_name: str
    username: str
    ssl_mode: str | None
    is_read_only: bool
    status: str
    last_tested_at: datetime | None
    last_error: str | None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ConnectionTestResponse(BaseModel):
    success: bool
    status: str
    error: str | None = None


class SchemaColumnResponse(BaseModel):
    name: str
    data_type: str
    nullable: bool


class SchemaTableResponse(BaseModel):
    schema_name: str
    table_name: str
    columns: list[SchemaColumnResponse]
