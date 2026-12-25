# API

All paths except `/health` and login need `Authorization: Bearer <token>` from `POST /api/v1/auth/login`
(body `{"username", "password", "otp"}`; `otp` only with two-step login). Roles and report access are checked
by the server. Interactive documentation with request and response schemas: `/docs` on a running install.
This table is generated from the OpenAPI description.

## Health

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/health` | Health Check |

## Authentication

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/v1/auth/login` | Login |
| `GET` | `/api/v1/auth/me` | Get Me |
| `POST` | `/api/v1/auth/logout` | Logout |
| `POST` | `/api/v1/auth/change-password` | Change Password |
| `POST` | `/api/v1/auth/mfa/setup` | Mfa Setup |
| `POST` | `/api/v1/auth/mfa/enable` | Mfa Enable |
| `POST` | `/api/v1/auth/mfa/disable` | Mfa Disable |

## Users

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/v1/users` | List Users |
| `POST` | `/api/v1/users` | Create User |
| `PATCH` | `/api/v1/users/{user_id}` | Update User |

## Dashboard

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/v1/dashboard/summary` | Get Dashboard Summary |

## Dashboard Templates

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/v1/dashboards/templates` | List Templates |
| `POST` | `/api/v1/dashboards/templates/{key}/match` | Match Template |
| `POST` | `/api/v1/dashboards/from-template` | Create From Template |
| `GET` | `/api/v1/dashboards/columns/{report_id}` | Describe Columns |
| `POST` | `/api/v1/dashboards/auto` | Create Automatically |
| `POST` | `/api/v1/dashboards/recommend` | Recommend |
| `POST` | `/api/v1/dashboards/combine` | Combine |

## BI Dashboards

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/v1/dashboards` | List Bi Dashboards |
| `POST` | `/api/v1/dashboards` | Create Bi Dashboard |
| `GET` | `/api/v1/dashboards/{dashboard_id}` | Get Bi Dashboard |
| `PATCH` | `/api/v1/dashboards/{dashboard_id}` | Update Bi Dashboard |
| `DELETE` | `/api/v1/dashboards/{dashboard_id}` | Delete Bi Dashboard |
| `POST` | `/api/v1/dashboards/{dashboard_id}/execute` | Execute Bi Dashboard |

## Excel & CSV Datasets

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/v1/datasets/inspect` | Inspect Spreadsheet |
| `GET` | `/api/v1/datasets` | List Datasets |
| `POST` | `/api/v1/datasets/upload` | Upload Dataset |
| `DELETE` | `/api/v1/datasets/{dataset_id}` | Delete Dataset |

## Audit Logs

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/v1/audit/verify` | Verify Audit Log |
| `GET` | `/api/v1/audit` | List Audit Logs |

## Database Connections

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/v1/connections` | List Connections |
| `POST` | `/api/v1/connections` | Create Connection |
| `PATCH` | `/api/v1/connections/{connection_id}` | Update Connection |
| `DELETE` | `/api/v1/connections/{connection_id}` | Delete Connection |
| `POST` | `/api/v1/connections/{connection_id}/test` | Test Database Connection |
| `GET` | `/api/v1/connections/{connection_id}/schema` | Get Connection Schema |

## Report Sharing

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/v1/reports/shared-with-me` | List Shared With Me |
| `GET` | `/api/v1/reports/{report_id}/shares` | List Report Shares |
| `POST` | `/api/v1/reports/{report_id}/shares` | Create Report Share |
| `DELETE` | `/api/v1/reports/{report_id}/shares/{share_id}` | Revoke Report Share |
| `POST` | `/api/v1/reports/shared/{share_token}/run-view` | Run Shared Token View |

## Reports

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/v1/reports/preview` | Preview Sql Query |
| `GET` | `/api/v1/reports` | List Reports |
| `POST` | `/api/v1/reports` | Create Report |
| `GET` | `/api/v1/reports/{report_id}` | Get Report |
| `PATCH` | `/api/v1/reports/{report_id}` | Update Report |
| `GET` | `/api/v1/reports/{report_id}/versions` | List Report Versions |
| `POST` | `/api/v1/reports/{report_id}/run-view` | Run Report Dashboard View |

## Executions

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/v1/executions` | List Executions |
| `POST` | `/api/v1/executions` | Trigger Execution |
| `POST` | `/api/v1/executions/{execution_id}/retry` | Retry Execution |
| `GET` | `/api/v1/executions/{execution_id}/download` | Download Execution Report |

## Schedules

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/v1/schedules` | List Schedules |
| `POST` | `/api/v1/schedules` | Create Schedule |
| `PATCH` | `/api/v1/schedules/{schedule_id}/toggle` | Toggle Schedule |
| `DELETE` | `/api/v1/schedules/{schedule_id}` | Delete Schedule |

## Approvals

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/v1/approvals` | List Approvals |
| `POST` | `/api/v1/approvals/{approval_id}/approve` | Approve Report |
| `POST` | `/api/v1/approvals/{approval_id}/reject` | Reject Report |

## Deliveries

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/v1/deliveries/configs` | List Delivery Configs |
| `POST` | `/api/v1/deliveries/configs` | Create Delivery Config |
| `GET` | `/api/v1/deliveries/logs` | List Delivery Logs |
| `POST` | `/api/v1/deliveries/logs/{log_id}/retry` | Retry Delivery |
