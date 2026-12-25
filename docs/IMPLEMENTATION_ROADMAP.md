# Implementation Roadmap

| Phase | Scope | Status |
|-------|-------|--------|
| 1 Audit | Gap analysis, architecture, security review | Done |
| 2 Identity | Lockout, MFA, revocation, object access | Partly: no custom roles, groups, branch scoping or SSO |
| 3 Data sources and SQL | Read-only role, parser guard | Partly: no MSSQL driver, schema permissions or pooling |
| 4 Templates | Immutable versions pinned to executions | Partly: designer features not started |
| 5 Execution and scheduling | Atomic claim, recovery, time zones, cron | Partly: no holidays, cancellation or concurrency limits |
| 6 Validation | Decimal arithmetic, severity, evidence | Partly: no cross-report or source-to-target reconciliation, rule versioning is via report version, no override workflow |
| 7 Maker-checker | Version-bound, tamper-checked, reasoned rejection | Partly: single level, report output only |
| 8 Delivery | Idempotent, retry, host-key pinning | Partly: no encryption of output, alerts or filename patterns |
| 9 Audit and observability | Hash chain | Partly: no metrics, tracing or SIEM export |
| 10 Performance and deployment | Backup/restore scripts | Partly: no benchmarks, TLS, non-root or CI |

## Next, in order
1. Data-source permissions and schema allow-lists.
2. MSSQL driver (needs EULA acceptance), then connector tests against real MSSQL, Oracle and MySQL.
3. TLS, non-root containers, dependency and image scanning, CI.
4. Data masking and retention.
5. Streaming generation, concurrency limits, then benchmarks.
6. Metrics, alerting and runbooks.
