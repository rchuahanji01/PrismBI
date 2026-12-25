# Changelog

## 1.0.0 (unreleased)

First public release, under the name PrismBI (previously BankFlow).

### Added
- Dashboards: templates, automatic design, visual editor, calculated measures, joins, themes, server-side
  aggregation
- Two-step login, lockout, per-report access, maker-checker bound to report version and file checksum
- Hash-chained audit log, backup and restore scripts, CI workflows, request IDs in logs

### Changed
- API, worker and scheduler containers run unprivileged
- Web port listens on 127.0.0.1 unless `HTTP_BIND` is set
- Fixed container names removed, so several installations can run on one host
- `python-jose` replaced by `PyJWT`; vulnerable dependencies upgraded

### Known issue
- `pillow` advisory CVE-2026-137940 had no fixed release and is ignored in the CI audit; re-check on upgrade.
