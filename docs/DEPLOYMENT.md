# Deployment

## Services

`nginx` (only published web port), `frontend`, `backend` (API; runs database migrations on start), `worker`,
`scheduler`, `postgres`, `rabbitmq` (management UI on 127.0.0.1:15672), `redis`.
Data lives in the volumes `postgres_data`, `reports_data`, `rabbitmq_data` and `redis_data`.
The API, worker and scheduler run as an unprivileged user.

## Production checklist

1. `cp .env.example .env`, then set `APP_ENV=production`. The API refuses to start while defaults remain.
2. Set `JWT_SECRET_KEY`, `ENCRYPTION_KEY`, `AUDIT_HMAC_KEY`, `SEED_ADMIN_PASSWORD`, `REPORT_READER_PASSWORD`,
   `POSTGRES_PASSWORD`, `RABBITMQ_PASSWORD`, and update `DATABASE_URL` and `CELERY_BROKER_URL` to match.
3. Put a TLS-terminating proxy in front, then set `HTTP_BIND` as needed. PrismBI does not provide TLS itself.
4. Set `DELIVERY_ALLOWED_EMAIL_DOMAINS` and `DELIVERY_ALLOWED_SFTP_HOSTS`; in production, empty means blocked.
5. Schedule `scripts/backup.sh` and test `scripts/restore.sh`. Keep the keys separately from backups.

Set secrets **before the first start**: changing `ENCRYPTION_KEY` or `AUDIT_HMAC_KEY` later makes stored
credentials unreadable or breaks audit verification. To rotate the encryption key, use `ENCRYPTION_KEY=new,old`.

## Variables

| Variable | Purpose |
|---|---|
| `APP_ENV` | `development` or `production` |
| `HTTP_BIND`, `HTTP_PORT` | Web address (default `127.0.0.1:80`) |
| `RABBITMQ_UI_PORT` | Broker UI port on localhost (15672) |
| `JWT_SECRET_KEY` | Signs login tokens (32+ characters) |
| `ENCRYPTION_KEY` | Fernet key for stored database and delivery passwords |
| `AUDIT_HMAC_KEY` | Keys the audit hash chain |
| `SEED_ADMIN_USERNAME`, `SEED_ADMIN_PASSWORD`, `SEED_ADMIN_EMAIL` | First administrator, on an empty database |
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`, `DATABASE_URL` | Application database |
| `REPORT_READER_PASSWORD` | Read-only role used by built-in and uploaded data |
| `RABBITMQ_USER`, `RABBITMQ_PASSWORD`, `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND`, `REDIS_URL` | Queue |
| `MAX_EXPORT_ROWS` | Export row limit (100000) |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_USE_TLS`, `SMTP_FROM_EMAIL` | Email delivery |
| `DELIVERY_ALLOWED_EMAIL_DOMAINS`, `DELIVERY_ALLOWED_SFTP_HOSTS` | Approved destinations, comma-separated |

## Upgrading

```bash
sh scripts/backup.sh
git pull
docker compose up -d --build --wait
```

Coming from a version before access controls were added: everyone signs in again, and non-administrators see
only reports they own or that are shared with them. The web port now listens on 127.0.0.1 unless `HTTP_BIND`
is set.

## Verifying

`curl http://localhost/health`. For a full check on a **test** installation:
`pip install httpx && python scripts/smoke_test.py --password <admin password>`.

## Troubleshooting

| Symptom | Check |
|---|---|
| Port 80 in use | Set `HTTP_PORT` |
| API exits in production | `docker compose logs backend` lists the settings still at their defaults |
| `502` after rebuilding only the API | `docker compose restart nginx` |
| Exports stay queued | `docker compose logs worker`; is `rabbitmq` healthy? |
| SQL Server connection fails | The ODBC driver is not included in the image |
| Tracing one request | Responses carry `X-Request-ID`; search the backend log for it |
