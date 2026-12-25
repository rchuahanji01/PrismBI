import io
import re
from datetime import datetime
from typing import Any

import openpyxl
import pandas as pd
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from pydantic import BaseModel
from sqlalchemy import or_, text
from sqlalchemy.orm import Session

from app.audit.service import record_audit_log
from app.core.config import get_settings
from app.database.session import get_db
from app.models.connection import DatabaseConnection, DatabaseType
from app.models.report import OutputFormat, ReportDefinition, UploadedDataset
from app.models.user import User, UserRole
from app.security.access import accessible_report_ids, require_owner
from app.security.encryption import encrypt_secret
from app.security.rbac import get_current_user, require_roles
from app.services.versioning import snapshot_of

router = APIRouter(prefix="/datasets", tags=["Excel & CSV Datasets"])


class SheetPreviewInfo(BaseModel):
    sheet_name: str
    row_count: int
    columns: list[str]
    sample_rows: list[dict[str, Any]]


class InspectFileResponse(BaseModel):
    filename: str
    file_type: str
    sheets: list[SheetPreviewInfo]


class UploadedDatasetResponse(BaseModel):
    id: int
    name: str
    source_filename: str
    file_type: str
    sheet_name: str | None
    table_name: str
    row_count: int
    columns_meta: list[dict[str, Any]] | None
    connection_id: int | None
    report_id: int | None
    created_at: datetime

    model_config = {"from_attributes": True}


def _sanitize_ident(name: str, fallback: str = "col") -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_]+", "_", name.strip().lower()).strip("_")
    if not cleaned or cleaned[0].isdigit():
        cleaned = f"{fallback}_{cleaned}"
    return cleaned[:55]


def _get_or_create_local_conn(db: Session, user: User) -> DatabaseConnection:
    conn = db.query(DatabaseConnection).filter(DatabaseConnection.name == "Demo Core Banking (PostgreSQL)").first()
    if conn:
        return conn
    conn = db.query(DatabaseConnection).filter(DatabaseConnection.name == "Uploaded Datasets (Local)").first()
    if conn:
        return conn
    conn = DatabaseConnection(
        name="Uploaded Datasets (Local)",
        description="Local storage for uploaded Excel & CSV datasets.",
        db_type=DatabaseType.POSTGRESQL,
        host="postgres",
        port=5432,
        database_name="bankflow",
        username=get_settings().REPORT_READER_USER,
        encrypted_password=encrypt_secret(get_settings().REPORT_READER_PASSWORD),
        is_read_only=True,
        status="CONNECTED",
        created_by_id=user.id,
    )
    db.add(conn)
    db.commit()
    db.refresh(conn)
    return conn


@router.post("/inspect", response_model=InspectFileResponse)
async def inspect_spreadsheet(
    file: UploadFile = File(...),
    _: User = Depends(require_roles(UserRole.ADMIN, UserRole.REPORT_CREATOR)),
) -> InspectFileResponse:
    """Inspect an uploaded CSV or Excel workbook and return sheet names, columns, and sample rows."""
    filename = file.filename or "upload"
    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Uploaded file is empty")

    lower = filename.lower()
    sheets_info: list[SheetPreviewInfo] = []

    if lower.endswith(".csv"):
        df = pd.read_csv(io.BytesIO(raw))
        sample = df.head(5).fillna("").to_dict(orient="records")
        sheets_info.append(
            SheetPreviewInfo(
                sheet_name="CSV",
                row_count=len(df),
                columns=[str(c) for c in df.columns],
                sample_rows=sample,
            )
        )
        return InspectFileResponse(filename=filename, file_type="CSV", sheets=sheets_info)

    if lower.endswith((".xlsx", ".xlsm", ".xls")):
        wb = openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
        for sname in wb.sheetnames:
            df = pd.read_excel(io.BytesIO(raw), sheet_name=sname)
            sample = df.head(5).fillna("").to_dict(orient="records")
            sheets_info.append(
                SheetPreviewInfo(
                    sheet_name=sname,
                    row_count=len(df),
                    columns=[str(c) for c in df.columns],
                    sample_rows=sample,
                )
            )
        wb.close()
        return InspectFileResponse(filename=filename, file_type="EXCEL", sheets=sheets_info)

    raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unsupported file type. Upload .xlsx, .xlsm, or .csv")


@router.get("", response_model=list[UploadedDatasetResponse])
def list_datasets(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[UploadedDataset]:
    query = db.query(UploadedDataset)
    ids = accessible_report_ids(db, current_user)
    if ids is not None:
        query = query.filter(
            or_(UploadedDataset.created_by_id == current_user.id, UploadedDataset.report_id.in_(ids))
        )
    return query.order_by(UploadedDataset.created_at.desc()).all()


@router.post("/upload", response_model=list[UploadedDatasetResponse], status_code=status.HTTP_201_CREATED)
def upload_dataset(
    request: Request,
    file: UploadFile = File(...),
    dataset_name: str = Form(...),
    import_mode: str = Form(default="SINGLE"),  # SINGLE or ALL_SHEETS
    sheet_name: str | None = Form(default=None),
    create_report: bool = Form(default=True),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.REPORT_CREATOR)),
) -> list[UploadedDataset]:
    """Ingest a CSV, a single Excel sheet, or an entire Excel workbook into queryable SQL tables."""
    filename = file.filename or "upload"
    raw = file.file.read()
    if not raw:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Uploaded file is empty")

    lower = filename.lower()
    is_csv = lower.endswith(".csv")
    is_excel = lower.endswith((".xlsx", ".xlsm", ".xls"))
    if not (is_csv or is_excel):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Only .xlsx, .xlsm, and .csv files are supported")

    local_conn = _get_or_create_local_conn(db, current_user)
    is_pg = bool(db.bind and db.bind.dialect.name == "postgresql")
    if is_pg:
        db.execute(text("CREATE SCHEMA IF NOT EXISTS uploaded_datasets;"))
        db.commit()

    frames: list[tuple[str | None, pd.DataFrame]] = []
    if is_csv:
        frames.append((None, pd.read_csv(io.BytesIO(raw))))
    else:
        xl = pd.ExcelFile(io.BytesIO(raw))
        if import_mode.upper() == "ALL_SHEETS":
            for sname in xl.sheet_names:
                df = xl.parse(sname)
                if not df.empty or len(df.columns) > 0:
                    frames.append((sname, df))
        else:
            target_sheet = sheet_name or xl.sheet_names[0]
            if target_sheet not in xl.sheet_names:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Sheet '{target_sheet}' not found")
            frames.append((target_sheet, xl.parse(target_sheet)))

    created_datasets: list[UploadedDataset] = []
    ts_suffix = int(datetime.now().timestamp())

    for idx, (sname, df) in enumerate(frames):
        # Sanitize column names uniquely
        clean_cols: list[str] = []
        seen_cols: set[str] = set()
        for c_idx, c in enumerate(df.columns):
            base = _sanitize_ident(str(c), fallback=f"col_{c_idx}")
            col_name = base
            counter = 1
            while col_name in seen_cols:
                col_name = f"{base}_{counter}"
                counter += 1
            seen_cols.add(col_name)
            clean_cols.append(col_name)
        df.columns = clean_cols

        sheet_label = f"{dataset_name} ({sname})" if (sname and len(frames) > 1) else dataset_name
        tbl_base = _sanitize_ident(f"{dataset_name}_{sname or 'csv'}_{ts_suffix}_{idx}", fallback="ds")
        schema_prefix = "uploaded_datasets." if is_pg else ""
        full_table = f"{schema_prefix}{tbl_base}"

        # Write dataframe to SQL table
        if is_pg:
            df.to_sql(tbl_base, con=db.bind, schema="uploaded_datasets", if_exists="replace", index=False)
        else:
            df.to_sql(tbl_base, con=db.bind, if_exists="replace", index=False)

        cols_meta = [{"name": col, "dtype": str(df[col].dtype)} for col in df.columns]
        numeric_cols = [col for col in df.columns if pd.api.types.is_numeric_dtype(df[col])]
        text_cols = [col for col in df.columns if col not in numeric_cols]

        rep_id: int | None = None
        if create_report:
            rep_name = sheet_label
            if db.query(ReportDefinition).filter(ReportDefinition.name == rep_name).first():
                rep_name = f"{sheet_label} #{ts_suffix}"
            rep = ReportDefinition(
                name=rep_name,
                description=f"Auto-generated from {filename}" + (f" [Sheet: {sname}]" if sname else ""),
                connection_id=local_conn.id,
                sql_query=f"SELECT * FROM {full_table}",
                parameters_schema=[],
                default_format=OutputFormat.EXCEL,
                template_config={
                    "title": rep_name,
                    "subtitle": f"Source: {filename}",
                    "currency_columns": [],
                    "totals_columns": numeric_cols[:3],
                    "pdf_orientation": "landscape",
                    "chart_config": {
                        "type": "bar",
                        "x_key": text_cols[0] if text_cols else (df.columns[0] if len(df.columns) > 0 else ""),
                        "y_key": numeric_cols[0] if numeric_cols else "",
                        "title": f"{rep_name} — Overview",
                    },
                },
                requires_approval=False,
                created_by_id=current_user.id,
            )
            db.add(rep)
            db.flush()
            db.add(snapshot_of(rep, current_user.id))
            rep_id = rep.id

        ds = UploadedDataset(
            name=sheet_label,
            source_filename=filename,
            file_type="CSV" if is_csv else "EXCEL",
            sheet_name=sname,
            table_name=full_table,
            row_count=len(df),
            columns_meta=cols_meta,
            connection_id=local_conn.id,
            report_id=rep_id,
            created_by_id=current_user.id,
        )
        db.add(ds)
        db.commit()
        db.refresh(ds)
        created_datasets.append(ds)

    record_audit_log(
        db,
        action="DATASET_UPLOADED",
        resource_type="uploaded_dataset",
        user=current_user,
        details={"filename": filename, "mode": import_mode, "tables_created": len(created_datasets)},
        ip_address=request.client.host if request.client else None,
    )
    return created_datasets


@router.delete("/{dataset_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_dataset(
    dataset_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.REPORT_CREATOR)),
) -> None:
    ds = db.query(UploadedDataset).filter(UploadedDataset.id == dataset_id).first()
    if not ds:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dataset not found")
    require_owner(current_user, ds.created_by_id)
    # Drop underlying table safely (table_name is strictly sanitized)
    if re.match(r"^[a-zA-Z0-9_.]+$", ds.table_name):
        try:
            db.execute(text(f"DROP TABLE IF EXISTS {ds.table_name}"))
        except Exception:
            pass
    db.delete(ds)
    record_audit_log(
        db, action="DATASET_DELETED", resource_type="uploaded_dataset", resource_id=dataset_id, user=current_user
    )
