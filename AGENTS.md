# Bordercore agent guide

Instructions for every coding agent working in this repository. `CLAUDE.md` imports this file, so Claude Code, Codex and any other agent read the same text. Edit this file, never `CLAUDE.md`.

The Django project is in `bordercore/`. React lives in `bordercore/front-end/react/`, and stylesheets in `bordercore/static/scss/`.

## Python imports

- Follow `[tool.isort]` in `pyproject.toml` for every Python file you create or edit, including tests. When adding a Django app, include its import package in `known_first_party`.
- From the repository root, run `.venv/bin/isort --settings-path . <files>` on those files. Review the diff for imports that must stay deferred or load in a specific order. Leave historical migrations untouched during import cleanup.
- Before committing or handing off the work, run `.venv/bin/isort --settings-path . --check-only --diff <files>` on the same files. It must exit 0.

## Design system routing

Before creating, restyling or reviewing any UI, read `DESIGN.md` and follow its pointers. This covers Django templates, React components, SCSS and CSS. Do not write UI from memory or by imitating a neighboring page.

## Design checks

- Run `.venv/bin/python3 bin/check_design.py` after any UI change. It must exit 0. The same check runs at commit and in CI.
- Never raise `design/violations-baseline.json` to get past a failure. Fix the violation instead. The baseline may only go down.
- Never use `git commit --no-verify`.

## Production data

The local database and the S3 buckets are production. `manage.py`, ORM calls and local uploads all hit live data. Never exercise writes or real uploads to verify a change. Reading a page in the browser is fine.
