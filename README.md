# Skarb

[![CI](https://github.com/birrgrrim/skarb/actions/workflows/ci.yml/badge.svg)](https://github.com/birrgrrim/skarb/actions/workflows/ci.yml)

Self-hosted personal finance tracker: income, expenses, investments, debts and Ukrainian FOP taxes, with reports and an MCP server for deeper analysis.

**Status:** early development. Accounts, transactions, balance checks, a spending overview, quarterly taxes and an investment overview work. See the [plan](docs/PLAN.md) and [milestones](https://github.com/birrgrrim/skarb/milestones).

## Stack

FastAPI, SQLAlchemy and SQLite on the backend; SvelteKit, TypeScript and Tailwind CSS on the frontend.

## Getting started

Requires [uv](https://docs.astral.sh/uv/) and Node.js 24. uv installs the right Python version.

```bash
make setup    # install dependencies and git hooks
make password # choose the login password
make dev      # API on http://localhost:42011, UI on http://localhost:42012
```

To look around first, run `make demo` (or `make demo LANGUAGE=uk`). It opens Skarb with an invented household on http://127.0.0.1:42013 and never touches your own data.

API documentation is at http://localhost:42011/api/docs.

| Command | What it does |
|---|---|
| `make demo` | Run Skarb with invented data |
| `make check` | Lint and type-check backend and frontend |
| `make test` | Run backend and frontend tests |
| `make format` | Format backend code |
| `make deploy HOST=name` | Install the current commit on a server, see [deployment](docs/DEPLOY.md) |
| `make build` | Build the frontend, which the backend then serves |
| `make api-types` | Regenerate frontend API types after an API change |

## Working with an assistant

Skarb is an MCP server at `/mcp`. Open "Access for AI" at the bottom of any page, create a key and run the command it shows. Claude can then read accounts, reports, transactions and taxes, and run read-only SQL. Other MCP clients that support Streamable HTTP can use the same address and key.

A key that allows drafts can also propose transactions, for example from a bank statement. They wait on the drafts page and count nowhere until you confirm them. An assistant can never change what is recorded.

- Whatever Claude reads is sent to Anthropic.
- The key is stored in the Claude Code settings on that computer. Revoke it on the same page.
- On macOS the terminal needs permission to reach the server: System Settings → Privacy & Security → Local Network.
- If Claude Code does not accept the certificate of the server, point `NODE_EXTRA_CA_CERTS` to its root certificate.

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `SKARB_DATA_DIR` | `data/` | Database and backups |
| `SKARB_FRONTEND_DIR` | `frontend/build/` | Built frontend to serve |
| `SKARB_DAILY_BACKUPS` | `true` | Back up once a day, and at startup after a pause |
| `SKARB_OFFSITE_DIR` | not set | Where encrypted backups wait to be copied off the machine |
| `SKARB_LOG_LEVEL` | `INFO` | Log level |
| `SKARB_SYNC_RATES` | `true` | Download official NBU exchange rates in the background |
| `SKARB_RATES_START` | `2020-01-01` | First day of exchange rate history |

Migrations run at startup. If the database already holds data, it is backed up to `backups/` in the data directory first.

## License

MIT
