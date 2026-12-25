from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.audit.service import record_audit_log
from app.connectors.manager import discover_schema, test_connection, uses_application_owner
from app.database.session import get_db
from app.models.connection import DatabaseConnection, DatabaseType
from app.models.report import ReportDefinition
from app.models.user import User, UserRole
from app.schemas.connection import (
    ConnectionCreate,
    ConnectionResponse,
    ConnectionTestResponse,
    ConnectionUpdate,
    SchemaColumnResponse,
    SchemaTableResponse,
)
from app.security.access import require_owner
from app.security.encryption import encrypt_secret
from app.security.rbac import require_roles

router = APIRouter(prefix="/connections", tags=["Database Connections"])


def _reject_owner_account(db_type: DatabaseType, database_name: str, username: str) -> None:
    if db_type == DatabaseType.POSTGRESQL and uses_application_owner(database_name, username):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The PrismBI application database owner cannot be used as a report data source",
        )


@router.get("", response_model=list[ConnectionResponse])
def list_connections(
    db: Session = Depends(get_db),
    _: User = Depends(require_roles(UserRole.ADMIN, UserRole.REPORT_CREATOR)),
) -> list[DatabaseConnection]:
    return db.query(DatabaseConnection).order_by(DatabaseConnection.id.asc()).all()


@router.post("", response_model=ConnectionResponse, status_code=status.HTTP_201_CREATED)
def create_connection(
    payload: ConnectionCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.REPORT_CREATOR)),
) -> DatabaseConnection:
    if db.query(DatabaseConnection).filter(DatabaseConnection.name == payload.name).first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Connection name already exists")
    _reject_owner_account(payload.db_type, payload.database_name, payload.username)

    conn = DatabaseConnection(
        name=payload.name,
        description=payload.description,
        db_type=payload.db_type,
        host=payload.host,
        port=payload.port,
        database_name=payload.database_name,
        username=payload.username,
        encrypted_password=encrypt_secret(payload.password),
        ssl_mode=payload.ssl_mode,
        is_read_only=payload.is_read_only,
        status="UNKNOWN",
        created_by_id=current_user.id,
    )
    db.add(conn)
    db.commit()
    db.refresh(conn)

    record_audit_log(
        db,
        action="CONNECTION_CREATED",
        resource_type="database_connection",
        resource_id=conn.id,
        user=current_user,
        details={"name": conn.name, "db_type": conn.db_type.value, "host": conn.host},
        ip_address=request.client.host if request.client else None,
    )
    return conn


@router.patch("/{connection_id}", response_model=ConnectionResponse)
def update_connection(
    connection_id: int,
    payload: ConnectionUpdate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.REPORT_CREATOR)),
) -> DatabaseConnection:
    conn = db.query(DatabaseConnection).filter(DatabaseConnection.id == connection_id).first()
    if not conn:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Connection not found")
    require_owner(current_user, conn.created_by_id)

    # A new target must come with its password, or the stored one could be sent to another server.
    retargeted = any(
        new is not None and new != old
        for new, old in (
            (payload.host, conn.host), (payload.port, conn.port),
            (payload.db_type, conn.db_type), (payload.username, conn.username),
        )
    )
    if retargeted and not payload.password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Re-enter the password when changing host, port, database type or username",
        )
    _reject_owner_account(
        payload.db_type or conn.db_type, payload.database_name or conn.database_name, payload.username or conn.username
    )

    if payload.name is not None:
        conn.name = payload.name
    if payload.description is not None:
        conn.description = payload.description
    if payload.db_type is not None:
        conn.db_type = payload.db_type
    if payload.host is not None:
        conn.host = payload.host
    if payload.port is not None:
        conn.port = payload.port
    if payload.database_name is not None:
        conn.database_name = payload.database_name
    if payload.username is not None:
        conn.username = payload.username
    if payload.password is not None and payload.password != "":
        conn.encrypted_password = encrypt_secret(payload.password)
    if payload.ssl_mode is not None:
        conn.ssl_mode = payload.ssl_mode
    if payload.is_read_only is not None:
        conn.is_read_only = payload.is_read_only

    db.commit()
    db.refresh(conn)

    record_audit_log(
        db,
        action="CONNECTION_UPDATED",
        resource_type="database_connection",
        resource_id=conn.id,
        user=current_user,
        details={"name": conn.name, "db_type": conn.db_type.value},
        ip_address=request.client.host if request.client else None,
    )
    return conn


@router.delete("/{connection_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_connection(
    connection_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.ADMIN)),
) -> None:
    conn = db.query(DatabaseConnection).filter(DatabaseConnection.id == connection_id).first()
    if not conn:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Connection not found")

    in_use = db.query(ReportDefinition).filter(ReportDefinition.connection_id == connection_id).first()
    if in_use:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot delete connection referenced by existing report definitions",
        )

    name = conn.name
    db.delete(conn)
    db.commit()

    record_audit_log(
        db,
        action="CONNECTION_DELETED",
        resource_type="database_connection",
        resource_id=connection_id,
        user=current_user,
        details={"name": name},
        ip_address=request.client.host if request.client else None,
    )


@router.post("/{connection_id}/test", response_model=ConnectionTestResponse)
def test_database_connection(
    connection_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.REPORT_CREATOR)),
) -> ConnectionTestResponse:
    conn = db.query(DatabaseConnection).filter(DatabaseConnection.id == connection_id).first()
    if not conn:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Connection not found")

    ok, err = test_connection(conn)
    conn.status = "CONNECTED" if ok else "ERROR"
    conn.last_tested_at = datetime.now(timezone.utc)
    conn.last_error = err
    db.commit()

    record_audit_log(
        db,
        action="CONNECTION_TESTED",
        resource_type="database_connection",
        resource_id=conn.id,
        user=current_user,
        details={"success": ok, "status": conn.status},
        ip_address=request.client.host if request.client else None,
    )
    return ConnectionTestResponse(success=ok, status=conn.status, error=err)


@router.get("/{connection_id}/schema", response_model=list[SchemaTableResponse])
def get_connection_schema(
    connection_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles(UserRole.ADMIN, UserRole.REPORT_CREATOR)),
) -> list[SchemaTableResponse]:
    conn = db.query(DatabaseConnection).filter(DatabaseConnection.id == connection_id).first()
    if not conn:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Connection not found")

    try:
        tables = discover_schema(conn)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Failed to discover database schema: {str(exc)[:200]}",
        ) from exc

    return [
        SchemaTableResponse(
            schema_name=t.schema_name,
            table_name=t.table_name,
            columns=[
                SchemaColumnResponse(name=c.name, data_type=c.data_type, nullable=c.nullable)
                for c in t.columns
            ],
        )
        for t in tables
    ]
