# Contributing

Thanks for helping. Open an issue before large changes so the approach can be agreed first.

## Setup
See "Local development" in the README.

## Pull requests
1. Branch from `main`; keep one topic per pull request.
2. Run `ruff check .` and `python -m pytest -q` in `backend/`, `npm run lint` and `npm run build` in `frontend/`.
3. Add a test for new behaviour. Database changes need an Alembic migration that preserves data.
4. Write commit messages as `feat:`, `fix:`, `docs:`, `refactor:`, `test:` or `chore:` plus a short summary.
5. Fill in the pull request template.

## Conventions
- Python 3.12 with type hints; business logic in services or modules, not route handlers.
- Access checks belong on the server (`app/security/access.py`); never rely on the interface alone.
- Never build SQL from user input without validating identifiers and binding values.
- Use synthetic data only. No credentials or customer data in code, tests or issues.

## Versioning and releases
Semantic versioning. Release checklist:
- [ ] CI passes on `main`
- [ ] `CHANGELOG.md` has the version and date
- [ ] Upgrade from the previous release tried on a copy of real-shaped data, then backup and restore
- [ ] Dependency audit reviewed, including ignored advisories
- [ ] Tag `vX.Y.Z` and publish release notes
