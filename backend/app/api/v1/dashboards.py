from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.audit.service import record_audit_log
from app.bi.engine import (
    Dataset,
    QuerySpecError,
    cross_tab,
    distinct_values,
    grouped,
    paired,
    single_value,
    table_rows,
)
from app.database.session import get_db
from app.models.connection import DatabaseConnection
from app.models.report import BIDashboard, ReportDefinition
from app.models.user import User, UserRole
from app.security.access import accessible_report_ids, require_owner
from app.security.rbac import get_current_user, require_roles

router = APIRouter(prefix="/dashboards", tags=["BI Dashboards"])


class DashboardWidgetConfig(BaseModel):
    id: str
    title: str
    subtitle: str | None = None
    report_id: int
    widget_type: str  # KPI_CARD, BAR_CHART, LINE_CHART, AREA_CHART, PIE_CHART, DONUT_CHART, DATA_TABLE
    col_span: int = Field(default=6, ge=2, le=12)
    height_px: int = Field(default=300, ge=120, le=700)
    x_key: str | None = None
    y_key: str | None = None
    y_keys: list[str] | None = None
    aggregation: str = "SUM"  # SUM, AVG, COUNT, MIN, MAX, RAW
    value_format: str = "NUMBER"  # NUMBER, CURRENCY, PERCENT
    color: str = "#1e40af"
    page: str | None = Field(default=None, max_length=80)
    currency: str = Field(default="USD", pattern=r"^[A-Z]{3}$")
    query: dict[str, Any] | None = None  # server-side aggregation spec; see app/bi/engine.py
    rule: dict[str, Any] | None = None  # {warn, bad, direction} colouring for KPI cards


class BIDashboardCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=160)
    description: str | None = None
    global_filters: list[dict[str, Any]] = Field(default_factory=list)
    widgets: list[DashboardWidgetConfig] = Field(default_factory=list)
    is_published: bool = True


class BIDashboardUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    global_filters: list[dict[str, Any]] | None = None
    widgets: list[DashboardWidgetConfig] | None = None
    is_published: bool | None = None


class BIDashboardResponse(BaseModel):
    id: int
    name: str
    description: str | None
    global_filters: list[dict[str, Any]] | None
    widgets: list[dict[str, Any]] | None
    is_published: bool
    created_by_id: int | None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class DashboardExecuteRequest(BaseModel):
    filters: dict[str, Any] = Field(default_factory=dict)
    cross_filter: dict[str, Any] | None = None  # {"field": "branch_name", "value": "Headquarters Main"}
    cross_filters: list[dict[str, Any]] = Field(default_factory=list)
    page: str | None = None


@router.get("", response_model=list[BIDashboardResponse])
def list_bi_dashboards(
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> list[BIDashboard]:
    return db.query(BIDashboard).order_by(BIDashboard.updated_at.desc()).all()


@router.get("/{dashboard_id}", response_model=BIDashboardResponse)
def get_bi_dashboard(
    dashboard_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> BIDashboard:
    dash = db.query(BIDashboard).filter(BIDashboard.id == dashboard_id).first()
    if not dash:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dashboard not found")
    return dash


@router.post("", response_model=BIDashboardResponse, status_code=status.HTTP_201_CREATED)
def create_bi_dashboard(
    payload: BIDashboardCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.REPORT_CREATOR)),
) -> BIDashboard:
    if db.query(BIDashboard).filter(BIDashboard.name == payload.name).first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Dashboard name already exists")

    dash = BIDashboard(
        name=payload.name,
        description=payload.description,
        global_filters=payload.global_filters,
        widgets=[w.model_dump() for w in payload.widgets],
        is_published=payload.is_published,
        created_by_id=current_user.id,
    )
    db.add(dash)
    db.commit()
    db.refresh(dash)

    record_audit_log(
        db,
        action="BI_DASHBOARD_CREATED",
        resource_type="bi_dashboard",
        resource_id=dash.id,
        user=current_user,
        details={"name": dash.name, "widget_count": len(payload.widgets)},
        ip_address=request.client.host if request.client else None,
    )
    return dash


@router.patch("/{dashboard_id}", response_model=BIDashboardResponse)
def update_bi_dashboard(
    dashboard_id: int,
    payload: BIDashboardUpdate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.REPORT_CREATOR)),
) -> BIDashboard:
    dash = db.query(BIDashboard).filter(BIDashboard.id == dashboard_id).first()
    if not dash:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dashboard not found")
    require_owner(current_user, dash.created_by_id)

    if payload.name is not None:
        dash.name = payload.name
    if payload.description is not None:
        dash.description = payload.description
    if payload.global_filters is not None:
        dash.global_filters = payload.global_filters
    if payload.widgets is not None:
        dash.widgets = [w.model_dump() for w in payload.widgets]
    if payload.is_published is not None:
        dash.is_published = payload.is_published

    db.commit()
    db.refresh(dash)

    record_audit_log(
        db,
        action="BI_DASHBOARD_UPDATED",
        resource_type="bi_dashboard",
        resource_id=dash.id,
        user=current_user,
        details={"name": dash.name},
        ip_address=request.client.host if request.client else None,
    )
    return dash


@router.delete("/{dashboard_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_bi_dashboard(
    dashboard_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.REPORT_CREATOR)),
) -> None:
    dash = db.query(BIDashboard).filter(BIDashboard.id == dashboard_id).first()
    if not dash:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dashboard not found")
    require_owner(current_user, dash.created_by_id)
    db.delete(dash)
    record_audit_log(
        db, action="BI_DASHBOARD_DELETED", resource_type="bi_dashboard", resource_id=dashboard_id, user=current_user
    )


@router.post("/{dashboard_id}/execute")
def execute_bi_dashboard(
    dashboard_id: int,
    payload: DashboardExecuteRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Aggregate every visual in the database, applying slicers and click-through filters."""
    dash = db.query(BIDashboard).filter(BIDashboard.id == dashboard_id).first()
    if not dash:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dashboard not found")

    widgets = [w for w in dash.widgets or [] if payload.page is None or (w.get("page") or "") == payload.page]
    report_ids = {int(w["report_id"]) for w in dash.widgets or [] if w.get("report_id")}
    reports = {
        r.id: r for r in db.query(ReportDefinition).filter(ReportDefinition.id.in_(report_ids)).all()
    } if report_ids else {}
    # A dashboard never widens access: visuals on reports the viewer cannot see return no data.
    allowed = accessible_report_ids(db, current_user)
    if allowed is not None:
        reports = {rid: rep for rid, rep in reports.items() if rid in allowed}

    datasets: dict[int, Dataset] = {}
    for rid, report in reports.items():
        conn = db.query(DatabaseConnection).filter(DatabaseConnection.id == report.connection_id).first()
        if conn:
            datasets[rid] = Dataset(report, conn, payload.filters)

    cross = list(payload.cross_filters or [])
    if payload.cross_filter and payload.cross_filter.get("field"):
        cross.append(payload.cross_filter)

    # Read each dataset's column list once, before the visuals are calculated side by side.
    broken: dict[int, str] = {}
    for rid, data in datasets.items():
        try:
            _ = data.columns
        except Exception as exc:
            broken[rid] = f"Could not read this data: {str(exc)[:200]}"
    active = [f for f, v in payload.filters.items() if v not in (None, "", [])] + [c["field"] for c in cross]

    def calculate(widget: dict[str, Any]) -> dict[str, Any]:
        rid = int(widget.get("report_id") or 0)
        data = datasets.get(rid)
        if data is None:
            return _empty("Report not available to you")
        if rid in broken:
            return _empty(broken[rid])
        try:
            out = _run_widget(data, widget, cross)
        except QuerySpecError as exc:
            return _empty(str(exc))
        except Exception as exc:
            return _empty(f"Could not calculate: {str(exc)[:200]}")
        # Say so when an active filter has no matching column here, so the figure is not misread.
        out["ignored_filters"] = sorted({f for f in active if f not in data.columns and f not in data.sql_params})
        return out

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(calculate, widgets))
    outputs = {str(w.get("id")): result for w, result in zip(widgets, results, strict=True)}

    # Slicer choices come from the whole dataset so a selection never hides the other options.
    choices: dict[str, list[Any]] = {}
    for slicer in dash.global_filters or []:
        name = slicer.get("name")
        for data in datasets.values():
            try:
                if name not in data.sql_params and name in data.columns:
                    choices[name] = sorted({*choices.get(name, []), *distinct_values(data, name)}, key=str)
            except Exception:
                continue  # that dataset's visuals already report the error

    return {"dashboard_id": dash.id, "name": dash.name, "widget_data": outputs, "available_fields": choices}


def _empty(error: str | None = None) -> dict[str, Any]:
    return {"columns": [], "rows": [], "row_count": 0, "kpi_value": None, "status": None, "error": error}


def _rule_status(rule: dict[str, Any] | None, value: float | None) -> str | None:
    if not rule or value is None:
        return None
    warn, bad = float(rule.get("warn", 0)), float(rule.get("bad", 0))
    if rule.get("direction") == "higher_is_good":
        return "bad" if value < bad else "warn" if value < warn else "good"
    return "bad" if value >= bad else "warn" if value >= warn else "good"


def _run_widget(data: Dataset, widget: dict[str, Any], cross: list[dict[str, Any]]) -> dict[str, Any]:
    kind = widget.get("widget_type")
    spec = widget.get("query")
    x_key, y_key = widget.get("x_key"), widget.get("y_key")
    out = _empty()

    if kind == "DATA_TABLE":
        spec = spec or {}
        rows = table_rows(data, spec.get("columns") or [], cross, spec.get("sort"), spec.get("where"))
        names = list(rows[0]) if rows else spec.get("columns") or data.columns[:12]
        out.update(columns=[{"name": n, "type": "str"} for n in names], rows=rows, row_count=len(rows))
        return out

    # Hand-built widgets carry x/y keys; express them as the same kind of query.
    agg = str(widget.get("aggregation") or "SUM").lower()
    if kind in ("KPI_CARD", "GAUGE"):
        measure = spec["measure"] if spec else (
            {"agg": "count"} if agg == "count" or not y_key else {"agg": "sum" if agg == "raw" else agg, "field": y_key}
        )
        value, count = single_value(data, measure, cross)
        out.update(kpi_value=value, row_count=count, status=_rule_status(widget.get("rule"), value))
        if spec and spec.get("date"):
            months = grouped(data, spec["date"], measure, cross, "month", limit=12)
            out["trend"] = [{"label": label, "value": v} for label, v in months if label != "(blank)"]
            if len(out["trend"]) > 1:
                last, previous = out["trend"][-1], out["trend"][-2]
                if previous["value"] and last["value"] is not None:
                    out["delta_pct"] = round((last["value"] - previous["value"]) * 100 / abs(previous["value"]), 1)
                    out["delta_label"] = f"{last['label']} vs {previous['label']}"
        return out

    if spec and kind in ("STACKED_BAR", "MATRIX"):
        series, rows = cross_tab(data, spec["group"], spec["series"], spec["measure"], cross, spec.get("bucket"))
        out.update(series=series, rows=rows, row_count=len(rows), group_field=spec["group"], series_field=spec["series"],
                   bucket=spec.get("bucket"), x_key="label")
        return out

    if spec and spec.get("measure2"):
        rows = paired(data, spec["group"], spec["measure"], spec["measure2"], cross,
                      limit=100 if kind == "SCATTER" else 20)
        out.update(rows=rows, row_count=len(rows), group_field=spec["group"], x_key="label", y_key="value")
        return out

    if spec:
        group, measure, bucket = spec["group"], spec["measure"], spec.get("bucket")
        x_key, y_key = "label", "value"
    else:
        group = x_key or data.columns[0]
        measure = {"agg": "count"} if agg == "count" else {"agg": "sum" if agg == "raw" else agg, "field": y_key}
        bucket = None
        x_key, y_key = group, y_key or "value"
    pairs = grouped(data, group, measure, cross, bucket, limit=36 if bucket else 20)
    out.update(
        columns=[{"name": x_key, "type": "str"}, {"name": y_key, "type": "float"}],
        rows=[{x_key: label, y_key: value} for label, value in pairs],
        row_count=len(pairs),
        x_key=x_key,
        y_key=y_key,
        group_field=group,
        bucket=bucket,
    )
    return out
