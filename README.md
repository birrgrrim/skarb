# Skarb

[![CI](https://github.com/birrgrrim/skarb/actions/workflows/ci.yml/badge.svg)](https://github.com/birrgrrim/skarb/actions/workflows/ci.yml)

Self-hosted personal finance tracker: income, expenses, investments, debts and Ukrainian FOP taxes, with reports and an MCP server for deeper analysis.

**Status:** early development. Accounts, transactions and balance checks work; reports do not exist yet. See the [plan](docs/PLAN.md) and [milestones](https://github.com/birrgrrim/skarb/milestones).

## Stack

FastAPI, SQLAlchemy and SQLite on the backend; SvelteKit, TypeScript and Tailwind CSS on the frontend.

## Getting started

Requires [uv](https://docs.astral.sh/uv/) and Node.js 24. uv installs the right Python version.

```bash
make setup    # install dependencies and git hooks
make password # choose the login password
make dev      # API on http://localhost:42011, UI on http://localhost:42012
```

API documentation is at http://localhost:42011/api/docs.

| Command | What it does |
|---|---|
| `make check` | Lint and type-check backend and frontend |
| `make test` | Run backend and frontend tests |
| `make format` | Format backend code |
| `make build` | Build the frontend, which the backend then serves |
| `make api-types` | Regenerate frontend API types after an API change |

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `SKARB_DATA_DIR` | `data/` | Database and backups |
| `SKARB_FRONTEND_DIR` | `frontend/build/` | Built frontend to serve |
| `SKARB_LOG_LEVEL` | `INFO` | Log level |
| `SKARB_SYNC_RATES` | `true` | Download official NBU exchange rates in the background |
| `SKARB_RATES_START` | `2020-01-01` | First day of exchange rate history |

Migrations run at startup. If the database already holds data, it is backed up to `backups/` in the data directory first.

## License

MIT
