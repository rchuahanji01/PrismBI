# Enterprise Gap Analysis

Audit date: 2026-12-25. "Before" is the code as received (git ref `refs/snapshots/pre-hardening`).

## Five critical gaps (addressed in this round)

| # | Before | Now |
|---|--------|-----|
| 1 | Built-in connections used the application database **superuser**; report SQL could read password hashes. The SQL filter allowed `SELECT ... INTO` and server-side file functions. | SELECT-only role `bankflow_reader`; the owner account is refused as a data source; dialect-aware SQL parsing that fails closed. |
| 2 | Any logged-in user, including viewers, could list, run and download every report and read share tokens. | Deny-by-default object access on reports, executions, downloads, dashboards, datasets, schedules, deliveries and shares. |
| 3 | No lockout, MFA, revocation or password policy; published default secrets accepted. | Lockout, TOTP MFA, token revocation, password policy, login throttling; production refuses default secrets. |
| 4 | Unapproved files downloadable; redelivered jobs re-ran; truncated data reported complete; formula injection; queued jobs used whatever the report said at run time. | Atomic job claim, pinned report version, checksum on artifacts, approval gating and supersession, truncation fails, one delivery record per destination, output escaping. |
| 5 | Audit rows silently editable; no migrations (`create_all`). | Hash-chained audit with verification; Alembic migrations that preserve data. |

## Also fixed
- WEEKLY schedules ignored the weekday, CRON schedules ran hourly, time zones were ignored.
- A validation rule on a misspelled column passed; money was summed in binary floating point.
- SFTP accepted any host key, and the UI had no way to enter SFTP credentials.

## Dashboards

Added: built-in banking templates, column matching, user rules, multi-page tabs, and aggregation in the
database (dashboards previously totalled only the first 500 rows).

Still open compared with a full BI tool: joins between datasets, a calculated-measure language,
drill-down and pivot tables, more visual types, dashboard sharing controls of its own, export of a
dashboard, scheduled refresh or snapshots, result caching, and user-editable templates. Performance has
been tried only with about 23,000 rows.

## Open gaps, by priority

**P1: before a pilot with real data**
- SQL Server: the image has no Microsoft ODBC driver, so **MSSQL connections do not work**. Installing it requires accepting Microsoft's EULA.
- Oracle, MySQL and MSSQL connectivity are untested here. Oracle, MySQL and MSSQL results are not restricted by schema; rely on account grants.
- Email delivery is untested against a real SMTP server.
- TLS is not configured (nginx serves HTTP only).
- Containers run as root; images and dependencies are not scanned.
- Data masking, sensitive-column classification, retention/expiry, watermarking.
- No per-data-source permissions: any report creator may query any configured connection, including all uploaded datasets.
- Connection hosts are not restricted (a creator can probe internal addresses).

**P2**
- Custom roles, fine-grained permissions, groups, department/branch scoping, access reviews.
- LDAP / AD / SAML / OIDC.
- Multi-level approval; approval of SQL, template, schedule and delivery changes before they take effect.
- Holiday calendars, business-day and quarterly/yearly schedules, missed-schedule alerts, schedule versioning.
- Streaming generation: results are held in memory up to `MAX_EXPORT_ROWS`; no per-user or per-database concurrency limits.
- Template designer: multiple data sheets, grouping, subtotals, logo, conditional formatting.
- Metrics, tracing, structured logs, alerting, dashboards, runbooks.
- API pagination and a uniform response envelope.
- Cancellation and priority of queued jobs; separate dead-letter queue.

**P3**
- CI pipeline, linting, Python type checking, automated UI tests.
- S3-compatible storage, storage quotas, external secret managers, SIEM export, Kubernetes.
