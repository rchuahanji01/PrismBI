"""Guided dashboard creation: pick a template, match your columns, add your own rules."""
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.audit.service import record_audit_log
from app.bi.auto import design, profile
from app.bi.engine import OPERATORS, Dataset, Query
from app.bi.templates import TEMPLATES, bind_visual, match_columns
from app.database.session import get_db
from app.models.connection import DatabaseConnection
from app.models.report import BIDashboard, OutputFormat, ReportDefinition
from app.models.user import User, UserRole
from app.security.access import require_report
from app.security.rbac import get_current_user, require_roles
from app.services.versioning import snapshot_of

router = APIRouter(prefix="/dashboards", tags=["Dashboard Templates"])
AUTHORS = require_roles(UserRole.ADMIN, UserRole.REPORT_CREATOR)


class MatchRequest(BaseModel):
    report_ids: list[int] = Field(..., min_length=1, max_length=20)


class SourceChoice(BaseModel):
    report_id: int
    mapping: dict[str, str] = Field(default_factory=dict)


class CustomRule(BaseModel):
    """'Count rows where <column> <operator> <value>', coloured when the count reaches a limit."""

    name: str = Field(..., min_length=2, max_length=80)
    source: str
    column: str
    operator: str
    value: str | None = None
    warn_at: float = 1
    bad_at: float = 1


class FromTemplateRequest(BaseModel):
    template: str
    name: str = Field(..., min_length=2, max_length=160)
    currency: Literal["INR", "USD", "EUR", "GBP"] = "INR"
    sources: dict[str, SourceChoice]
    rules: list[CustomRule] = Field(default_factory=list, max_length=20)


def _template(key: str) -> dict[str, Any]:
    if key not in TEMPLATES:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown template")
    return TEMPLATES[key]


def _dataset(db: Session, user: User, report_id: int) -> tuple[ReportDefinition, Dataset]:
    report = require_report(db, user, report_id)
    conn = db.query(DatabaseConnection).filter(DatabaseConnection.id == report.connection_id).first()
    if not conn:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Database connection not found")
    try:
        data = Dataset(report, conn)
        _ = data.columns  # fail here, with the report's name, if the data cannot be read
        return report, data
    except Exception as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Could not read '{report.name}': {str(exc)[:200]}") from exc


def _columns(db: Session, user: User, report_id: int) -> list[str]:
    return _dataset(db, user, report_id)[1].columns


@router.get("/templates")
def list_templates(_: User = Depends(AUTHORS)) -> list[dict[str, Any]]:
    return [
        {
            "key": t["key"], "name": t["name"], "description": t["description"],
            "pages": [p["name"] for p in t["pages"]],
            "sources": [
                {"key": s["key"], "label": s["label"], "required": s["required"],
                 "fields": [{"key": f["key"], "label": f["label"]} for f in s["fields"]]}
                for s in t["sources"]
            ],
        }
        for t in TEMPLATES.values()
    ]


@router.post("/templates/{key}/match")
def match_template(
    key: str, payload: MatchRequest, db: Session = Depends(get_db), current_user: User = Depends(AUTHORS)
) -> dict[str, Any]:
    """Suggest which dataset feeds each source and which column feeds each field."""
    template = _template(key)
    columns = {rid: _columns(db, current_user, rid) for rid in payload.report_ids}
    suggestions: dict[str, Any] = {}
    for source in template["sources"]:
        scored = []
        for rid, cols in columns.items():
            mapping = match_columns(source["fields"], cols)
            if all(r in mapping for r in source["required"]):
                scored.append((len(mapping), rid, mapping))
        if scored:
            _, rid, mapping = max(scored, key=lambda s: s[0])
            suggestions[source["key"]] = {"report_id": rid, "mapping": mapping}
    return {"columns": columns, "suggestions": suggestions}


@router.post("/from-template", status_code=status.HTTP_201_CREATED)
def create_from_template(
    payload: FromTemplateRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(AUTHORS),
) -> dict[str, Any]:
    template = _template(payload.template)
    if db.query(BIDashboard).filter(BIDashboard.name == payload.name).first():
        raise HTTPException(status.HTTP_409_CONFLICT, "Dashboard name already exists")

    sources = {s["key"]: s for s in template["sources"]}
    chosen = {k: v for k, v in payload.sources.items() if k in sources}
    if not chosen:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choose data for at least one source")

    columns: dict[str, list[str]] = {}
    for key, choice in chosen.items():
        columns[key] = _columns(db, current_user, choice.report_id)
        known = {f["key"] for f in sources[key]["fields"]}
        choice.mapping = {f: c for f, c in choice.mapping.items() if f in known and c}
        unknown = sorted(set(choice.mapping.values()) - set(columns[key]))
        missing = [r for r in sources[key]["required"] if r not in choice.mapping]
        if unknown or missing:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                f"{sources[key]['label']}: " + (f"unknown columns {unknown}" if unknown else f"map these first: {missing}"),
            )

    widgets: list[dict[str, Any]] = []
    skipped: list[str] = []

    def add(page: str, report_id: int, kind: str, title: str, query: dict, fmt: str, span: int, rule: dict | None):
        widgets.append({
            "id": f"t{len(widgets) + 1}", "page": page, "report_id": report_id, "widget_type": kind, "title": title,
            "query": query, "value_format": fmt, "currency": payload.currency, "col_span": span,
            "height_px": 140 if kind == "KPI_CARD" else 300, "rule": rule, "aggregation": "SUM",
            "color": "#1e40af",
        })

    for page in template["pages"]:
        choice = chosen.get(page["source"])
        if not choice:
            continue
        for visual in page["visuals"]:
            query = bind_visual(visual, choice.mapping)
            if query is None:
                skipped.append(f"{page['name']}: {visual['title']}")
                continue
            add(page["name"], choice.report_id, visual["type"], visual["title"], query,
                visual.get("format", "NUMBER"), visual["span"], visual.get("rule"))

    for rule in payload.rules:
        choice = chosen.get(rule.source)
        if not choice or rule.column not in columns[rule.source] or rule.operator not in OPERATORS:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Rule '{rule.name}' refers to unknown data or operator")
        if rule.operator not in ("empty", "not_empty") and rule.value in (None, ""):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Rule '{rule.name}' needs a value")
        where = [rule.column, rule.operator, rule.value]
        limits = {"warn": rule.warn_at, "bad": rule.bad_at, "direction": "higher_is_bad"}
        add("My Rules", choice.report_id, "KPI_CARD", rule.name,
            {"measure": {"agg": "count", "where": where}}, "NUMBER", 4, limits)
        add("My Rules", choice.report_id, "DATA_TABLE", f"{rule.name}: matching rows",
            {"columns": list(dict.fromkeys([rule.column, *choice.mapping.values()]))[:8], "where": where},
            "NUMBER", 12, None)

    if not widgets:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "No visuals could be built from the mapped columns")

    slicers: dict[str, dict[str, Any]] = {}
    for key, choice in chosen.items():
        for name in sources[key]["slicers"]:
            if column := choice.mapping.get(name):
                label = next(f["label"] for f in sources[key]["fields"] if f["key"] == name)
                slicers.setdefault(column, {"name": column, "label": label, "type": "multi_select"})

    dashboard = BIDashboard(
        name=payload.name,
        description=f"Built from the '{template['name']}' template",
        global_filters=list(slicers.values()),
        widgets=widgets,
        is_published=True,
        created_by_id=current_user.id,
    )
    db.add(dashboard)
    db.commit()
    db.refresh(dashboard)
    record_audit_log(
        db, action="BI_DASHBOARD_CREATED", resource_type="bi_dashboard", resource_id=dashboard.id, user=current_user,
        details={"name": dashboard.name, "template": template["key"], "widget_count": len(widgets)},
        ip_address=request.client.host if request.client else None,
    )
    return {"id": dashboard.id, "widgets": len(widgets), "skipped": skipped}


class AutoRequest(BaseModel):
    report_id: int
    name: str = Field(..., min_length=2, max_length=160)
    currency: Literal["INR", "USD", "EUR", "GBP"] = "INR"


class CombineRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=140)
    left_report_id: int
    right_report_id: int
    left_key: str
    right_key: str
    how: Literal["left", "inner"] = "left"


def _save(db: Session, user: User, request: Request, name: str, description: str, widgets: list, slicers: list) -> dict:
    if db.query(BIDashboard).filter(BIDashboard.name == name).first():
        raise HTTPException(status.HTTP_409_CONFLICT, "Dashboard name already exists")
    dashboard = BIDashboard(
        name=name, description=description, global_filters=slicers, widgets=widgets, is_published=True,
        created_by_id=user.id,
    )
    db.add(dashboard)
    db.commit()
    db.refresh(dashboard)
    record_audit_log(
        db, action="BI_DASHBOARD_CREATED", resource_type="bi_dashboard", resource_id=dashboard.id, user=user,
        details={"name": name, "widget_count": len(widgets)},
        ip_address=request.client.host if request.client else None,
    )
    return {"id": dashboard.id, "widgets": len(widgets), "skipped": []}


@router.get("/columns/{report_id}")
def describe_columns(
    report_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)
) -> dict[str, Any]:
    """Columns of a report with their kind, for the visual editor."""
    _, data = _dataset(db, current_user, report_id)
    columns, rows = profile(data)
    return {"columns": columns, "rows": rows}


@router.post("/auto", status_code=status.HTTP_201_CREATED)
def create_automatically(
    payload: AutoRequest, request: Request, db: Session = Depends(get_db), current_user: User = Depends(AUTHORS)
) -> dict[str, Any]:
    """Design a dashboard from the data itself, without a template."""
    report, data = _dataset(db, current_user, payload.report_id)
    widgets = design(data, payload.currency)
    for index, widget in enumerate(widgets, start=1):
        widget.update(id=f"a{index}", report_id=report.id, aggregation="SUM", color="#257de0", rule=None)
    donuts = [w for w in widgets if w["widget_type"] in ("DONUT_CHART", "HBAR_CHART", "TREEMAP")]
    slicers = [
        {"name": w["query"]["group"], "label": w["query"]["group"].replace("_", " ").title(), "type": "multi_select"}
        for w in donuts[:4]
    ]
    return _save(db, current_user, request, payload.name, f"Designed from '{report.name}'", widgets, slicers)


@router.post("/recommend")
def recommend(
    payload: MatchRequest, db: Session = Depends(get_db), current_user: User = Depends(AUTHORS)
) -> list[dict[str, Any]]:
    """Rank templates by how much of each the chosen data can fill."""
    columns = [_columns(db, current_user, rid) for rid in payload.report_ids]
    scores = []
    for template in TEMPLATES.values():
        if template["key"] == "generic":
            continue
        found = total = 0
        for source in template["sources"]:
            best = 0
            for cols in columns:
                mapping = match_columns(source["fields"], cols)
                if all(r in mapping for r in source["required"]):
                    best = max(best, len(mapping))
            found += best
            total += len(source["fields"])
        scores.append({"key": template["key"], "score": round(found * 100 / total)})
    return sorted(scores, key=lambda s: s["score"], reverse=True)


@router.post("/combine", status_code=status.HTTP_201_CREATED)
def combine(
    payload: CombineRequest, request: Request, db: Session = Depends(get_db), current_user: User = Depends(AUTHORS)
) -> dict[str, Any]:
    """Join two datasets on a key into a new report that dashboards can use."""
    left, a = _dataset(db, current_user, payload.left_report_id)
    right, b = _dataset(db, current_user, payload.right_report_id)
    if left.connection_id != right.connection_id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Both datasets must be on the same database connection")
    if a.sql_params or b.sql_params:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Reports with parameters cannot be combined")
    if payload.left_key not in a.columns or payload.right_key not in b.columns:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "The key column is not in that dataset")
    if db.query(ReportDefinition).filter(ReportDefinition.name == payload.name).first():
        raise HTTPException(status.HTTP_409_CONFLICT, "A report with this name already exists")

    # A repeated key on the right would duplicate left rows and silently inflate every total.
    key = b.quote(payload.right_key)
    row = Query(b).run(f"SELECT COUNT({key}) AS n, COUNT(DISTINCT {key}) AS d FROM ({b.sql}) bf", 1)[0]
    if row["n"] != row["d"]:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            f"'{payload.right_key}' repeats in '{right.name}', so totals would be counted more than once. "
            "Choose a lookup dataset where each key appears once.",
        )

    taken = set(a.columns)
    select = [f"l.{a.quote(c)}" for c in a.columns]
    for column in b.columns:
        if column == payload.right_key:
            continue
        alias, n = column, 2
        while alias in taken:
            alias, n = f"{column}_{n}", n + 1
        taken.add(alias)
        quoted = b.quote(column)
        select.append(f"r.{quoted}" if alias == column else f"r.{quoted} AS {quoted[0]}{alias}{quoted[-1]}")
    kind = "CHAR" if a.conn.db_type.value == "MYSQL" else "VARCHAR(400)"
    sql = (
        f"SELECT {', '.join(select)} FROM ({a.sql}) l {'LEFT' if payload.how == 'left' else 'INNER'} JOIN ({b.sql}) r "
        f"ON CAST(l.{a.quote(payload.left_key)} AS {kind}) = CAST(r.{key} AS {kind})"
    )
    report = ReportDefinition(
        name=payload.name, description=f"{left.name} joined with {right.name}", connection_id=left.connection_id,
        sql_query=sql, parameters_schema=[], default_format=OutputFormat.EXCEL,
        template_config={"title": payload.name}, requires_approval=left.requires_approval or right.requires_approval,
        created_by_id=current_user.id,
    )
    db.add(report)
    db.flush()
    db.add(snapshot_of(report, current_user.id))
    db.commit()
    record_audit_log(
        db, action="REPORT_CREATED", resource_type="report_definition", resource_id=report.id, user=current_user,
        details={"name": report.name, "combined_from": [left.id, right.id]},
        ip_address=request.client.host if request.client else None,
    )
    return {"report_id": report.id, "columns": len(select)}
