# Architecture

A modular monolith with three process types, kept from the original design.

```
browser -> nginx -> React SPA
                 -> FastAPI (api)  --+--> PostgreSQL (metadata, audit)
scheduler ----------------------------+--> RabbitMQ -> Celery worker --> source databases (read-only)
                                                                    --> report files -> delivery
```

## Decisions

| Decision | Reason | Cost |
|----------|--------|------|
| Keep the monolith; add modules (`security/access.py`, `services/`) | Working code; one authorization rule set is easier to review than several | Some business logic is still in route handlers |
| Database account is the SQL security boundary; parser is a second layer | No parser covers every dialect function | Operators must provision read-only accounts |
| Report versions are immutable snapshots, pinned on each execution | A queued or approved artifact must match a known definition | Editing a report supersedes pending approvals |
| Job claim by conditional `UPDATE` | Queues redeliver; the database decides who runs | A dead worker's job needs the stale reaper |
| One delivery row per execution and destination | Prevents double sends on retry | A crash mid-send leaves the row `PENDING`; it is not resent automatically |
| Audit hash chain under a PostgreSQL advisory lock | Tamper evidence without new infrastructure | Audit writes are serialized |
| Alembic runs at API start | Single-server pilot simplicity | For several API replicas, run migrations as a separate step |

## Execution states
`PENDING/QUEUED -> RUNNING -> VALIDATING -> GENERATING -> AWAITING_APPROVAL | COMPLETED | FAILED`.
Approval moves `AWAITING_APPROVAL` to `COMPLETED` or `FAILED`. `failure_code` is one of
`VALIDATION, TRUNCATED, CONNECTION, REJECTED, STALE, NOT_FOUND, ERROR`; only `CONNECTION` retries automatically.

## Access model
Administrators see everything. Others see a report if they own it or hold an unexpired share
(VIEW, EXECUTE, EDIT), capped by role. Reviewers may additionally open files awaiting approval.

## Schema changes
Add a revision in `backend/migrations/versions`. `0001` creates missing tables from the current
models, so later revisions must check before adding (see `0002`).

## Extension points
SSO would replace the credential check in `api/v1/auth.py` and keep token issue unchanged.
New delivery types belong in `services/delivery_service.py`.

## Dashboards

```mermaid
sequenceDiagram
  participant B as Browser
  participant A as API
  participant D as Data source (read-only)
  B->>A: execute dashboard (page, filters)
  A->>A: check the viewer's access to every report
  loop each visual on the page, in parallel
    A->>D: one aggregate query around the report's SQL
    D-->>A: grouped result
  end
  A-->>B: figures, filter choices, unapplied filters
```

| Module | Responsibility |
|---|---|
| `app/bi/engine.py` | Aggregate queries; column names checked against the dataset, values bound |
| `app/bi/formula.py` | Calculated measures parsed to a small allowed syntax |
| `app/bi/templates.py` | Banking templates and column matching |
| `app/bi/auto.py` | Column profiling and automatic layout |
| `frontend/src/components/bi/` | Visuals, themes, visual editor |
