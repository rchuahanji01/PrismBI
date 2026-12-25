# Security Review

Self-review by the implementer, 2026-12-25. It is not a penetration test or a compliance assessment,
and no claim of RBI, ISO 27001 or SOC 2 compliance is made.

## Controls in place

| Area | Control | Verified by |
|------|---------|-------------|
| SQL | SELECT-only role; parser rejects DML, DDL, `INTO`, locks, dangerous functions | tests; live PostgreSQL privilege checks |
| Authorization | Server-side object checks, deny by default | tests; viewer workflow |
| Authentication | bcrypt, lockout, TOTP with replay protection, revocation, password policy, nginx throttle | tests; HTTP 429 observed |
| Secrets | Fernet with key rotation; production start-up refuses defaults | tests |
| Files | Path confinement, SHA-256 checked at download, approval and delivery | tests |
| Output | Excel/CSV formula neutralisation, PDF markup escaping | Excel tested; CSV and PDF by review only |
| Delivery | SFTP host-key pinning, destination allow-lists | SFTP against a test server |
| Audit | Hash chain (HMAC when `AUDIT_HMAC_KEY` is set) | tests; live verification |

## Residual risks
1. **Audit chain limits.** Removing the newest entries is not detected. Without `AUDIT_HMAC_KEY` a database
   administrator can rewrite the chain. With it, anyone holding the key and database access still can.
   Entries written before the upgrade are not covered. Export to an external log store for real assurance.
2. **SQL Server** has no read-only transaction: account grants are the only barrier besides the parser.
3. Any report creator can use any configured connection, and therefore read any uploaded dataset.
4. Token is kept in `localStorage`; an XSS flaw would expose it. The CSP limits, but does not remove, this.
5. No TLS, no encryption at rest for report files or the database, containers run as root.
6. `/docs` and `/openapi.json` are reachable without login.
7. A shared link lets any signed-in holder view that report until it expires.
8. A logged-out or password-changed user loses all sessions; there is no per-device session list or idle timeout.
9. Dependencies have not been scanned. `python-jose` should be reviewed for replacement.
10. The built-in `admin` account keeps its seeded password until someone changes it.

## Production checklist
Set `APP_ENV=production`, unique `JWT_SECRET_KEY`, `ENCRYPTION_KEY`, `AUDIT_HMAC_KEY`,
`REPORT_READER_PASSWORD`, `SEED_ADMIN_PASSWORD`, database and broker passwords; terminate TLS;
set the delivery allow-lists; create one read-only account per data source; enable MFA for
administrators and reviewers.

Changing `ENCRYPTION_KEY` on an existing install requires `new,old` so stored secrets stay readable.
