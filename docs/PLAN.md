# Skarb: project plan

Self-hosted personal finance tracker running on a Mac mini. It tracks income, expenses, investments, debts, loans and Ukrainian sole proprietor (FOP) taxes, produces reports, and exposes the data over MCP for deeper analysis.

## Scope decisions

- One user at first. Multi-user support is a late milestone, but the schema carries `user_id` from day one.
- LAN access only. No public exposure.
- Manual entry first. Bank and broker integrations come later, one at a time, behind a common importer interface.
- Tax support targets Ukraine, FOP on the single tax.
- Base currency: UAH. Accounts can be in any currency.

## Stack

Aligned with [BeanBrain](https://github.com/birrgrrim/beanbrain), a sibling project deployed the same way. Deliberate differences are listed below the table.

| Layer | Choice | Why |
|---|---|---|
| Backend | Python, FastAPI, Pydantic | Typed API, OpenAPI schema for free |
| Database | SQLite (WAL mode) | One file, no server to run, trivial backups; ample for one household |
| ORM and migrations | SQLAlchemy, Alembic | Leaves the door open to PostgreSQL |
| Analytics | SQL first, Polars when SQL gets awkward | Avoids a second data store |
| Frontend | SvelteKit (Svelte 5), TypeScript, Tailwind CSS v4 | Same as BeanBrain; API client generated from OpenAPI |
| Charts | Apache ECharts | Covers Sankey, treemap, calendar heatmap and time series |
| MCP | Official MCP Python SDK, streamable HTTP | Mounted in the FastAPI app, shares its service layer |
| Tooling | uv, ruff, pytest, mypy; npm, svelte-check; Makefile | Same commands as BeanBrain, plus mypy for the money code |
| Hosting | launchd under the `services` user, behind the existing Caddy | No Docker VM needed; one more site in a proxy that already runs |

### Reused from BeanBrain

- `backend/` + `frontend/` layout, Makefile targets, CI workflow, release tarball
- Alembic with `render_as_batch=True`, migrations applied at startup
- Database backups named with release version and migration number
- Issue, branch, PR and milestone workflow
- EN/UA interface

### Different on purpose

- **Static frontend build** (`adapter-static` in SPA mode) instead of `adapter-node`: one process to run instead of two, and no need for server rendering.
- **Generated API types** instead of hand-written ones.
- **Own ports**: production 8010, next to BeanBrain on the server. Development uses 42011 (API) and 42012 (UI), away from the ports common on a work laptop.
- **Python package named `skarb`, not `app`,** so processes are distinguishable. BeanBrain's `make prod-stop` matches `uvicorn app.main:app` by name.
- **Deployment files in git** (no secrets), so the setup can be rebuilt from the repository.
- **Backup before every migration**, since this is financial data.

## Deployment requirements

- A dedicated service user, launchd daemons, and a shared Caddyfile that imports one file per site.
- HTTPS through Caddy's internal CA, since Skarb has a login.
- Data directory with mode 700, files 600.
- Backups through SQLite's online backup API. With WAL, `cp` of the main file can miss recent writes.
- Backup age shown in the UI, with a warning when it is older than 48 hours.
- A second, encrypted backup copy off the machine.
- Missed jobs (backup, FX rates) are caught up at startup.
- Python version pinned and managed by uv, independent of Homebrew upgrades.

Machine-specific notes live in `docs/local/`, which is not tracked.

## Architecture principles

1. **Double-entry ledger under the hood.** Every transaction has two or more postings that sum to zero. Transfers, loan payments (principal and interest) and investments then need no special cases. The UI shows simple "expense / income / transfer" forms.
2. **No floats for money.** Amounts are integers in minor units plus a currency code. SQLite has no native decimal type, so `Numeric` columns would pass through floats. Security quantities, prices and FX rates are stored as decimal strings.
3. **Currency conversion is recorded, not recomputed.** Each posting stores its original amount and its UAH amount at the transaction date. Net worth is revalued separately at current rates.
4. **Tax rules are dated data, not code.** Rates, minimum wage, limits and deadlines are rows with `valid_from` / `valid_to`, so past periods always reproduce.
5. **One service layer.** REST and MCP call the same functions, so their numbers cannot disagree.
6. **Data stays out of git.** The database, backups, statements and secrets live outside the repository.

## Core data model

- `users`
- `people`: household members. A person is not a login: accounts have a holder, and spending can be for someone.
- `accounts`: `user_id`, type (asset, liability, income, expense, equity), currency, institution, holder, business flag. Categories are income and expense accounts.
- `transactions`: `user_id`, date, payee, note, source, external id (for deduplication)
- `postings`: transaction, account, amount, UAH amount, optional person the spending was for
- `tags`, `transaction_tags`
- `counterparties`: clients and payees; FOP income links to one
- `fx_rates`: date, currency, NBU rate
- `loans`: linked liability account, principal, rate, schedule terms; also covers money lent to others
- `securities`, `trades`, `prices`
- `tax_profiles`, `tax_rules`, `tax_obligations`
- `budgets`, `recurring_rules`

`user_id` sits on every top-level entity. Child rows inherit ownership from their parent.

## Milestones

Tracked in [GitHub milestones](https://github.com/birrgrrim/skarb/milestones). Issues are created when a milestone starts.

### Order of work

Milestones keep their numbers, but follow the questions Skarb has to answer:

1. **Where did the money go?** Reports from M2.
2. **How much tax do I owe, and what goes into the form?** M4, before the declaration for Q4 2026.
3. Deployment and backups, the rest of M1. From here on data lives only in Skarb.
4. **Statements through MCP.** M3 with the importer from M7. This is the main way to enter data; the form is the fallback.
5. **What do I owe, and how close am I to paying it off?** M5.
6. **What do I own, and does it work?** M6.
7. Monthly PDF summary, built from all of the above. A simple version can come earlier.

Budgets, bank APIs, crypto and M8 come later.

### M0. Foundation

- [x] Repository layout: `backend/`, `frontend/`, `docs/`
- [x] Python and TypeScript tooling, pre-commit hooks, GitHub Actions
- [x] FastAPI skeleton with a health endpoint, settings and logging
- [x] SQLAlchemy and Alembic, SQLite pragmas (WAL, foreign keys)
- [x] SvelteKit skeleton with generated API types
- [x] README and `CLAUDE.md`

**Done when:** one command starts the app locally and CI is green.

### M1. Ledger and manual entry (MVP)

- [ ] Users, accounts, transactions and postings, with the zero-sum rule enforced
- [ ] Money type and tests, including rounding
- [ ] NBU exchange rates: daily fetch and historical backfill
- [ ] Default category tree, tags
- [ ] Fast entry form for expense, income and transfer; usable from a phone
- [ ] Transaction list with search, filters, edit and delete
- [ ] Opening balances and balance reconciliation
- [ ] Single-password login
- [ ] Deployment to the Mac mini: launchd, shared Caddyfile, `skarb.mini` DNS record, HTTPS
- [ ] Nightly online backup, backup age warning, off-machine copy, tested restore

**Done when:** a full week of real spending is recorded on the Mac mini and balances match reality.

### M2. Dashboard and reports

- [ ] Monthly, quarterly and yearly reports with period comparison
- [x] Cash flow, spending by category, net worth over time
- [ ] Savings rate
- [ ] Income-to-expense Sankey diagram
- [ ] Budgets by category
- [ ] Monthly PDF summary: what was earned, spent, saved and invested, and what the investments brought in
- [ ] CSV export

**Done when:** a month can be closed and reviewed using only Skarb.

### M3. MCP server

- [x] MCP endpoint in the FastAPI app, protected by access keys that can be revoked
- [x] Read tools: accounts, transactions, period summary, comparison, net worth
- [x] Read-only SQL tool: separate read-only connection, row limit and timeout
- [x] Schema description so the model can write correct queries
- [x] Write tools that turn a bank statement into draft transactions: categories, duplicates, transfers between own accounts. Drafts are confirmed in the UI

**Done when:** Claude can answer "why did I spend more this quarter?" with numbers matching the reports.

### M4. FOP taxes

- [ ] Tax profile: group, VAT status, registration date
- [ ] Dated rules for single tax, military levy, social contribution (ESV) and income limits
- [ ] Marking of FOP income, with foreign currency converted at the NBU rate on the date of receipt
- [ ] Obligations per period: accrued, paid, outstanding
- [ ] Amounts due and their deadlines, no reminders
- [ ] Quarter and year-to-date tables: income, 5%, 1%, ESV, paid, remaining
- [ ] Income limit tracker with a year-end forecast
- [ ] Figures needed to fill in the declaration
- [ ] Reconciliation against at least one previously filed declaration

**Done when:** calculated figures match a filed declaration to the kopiyka.

### M5. Debts and loans

- [x] Loans with a payment calendar, calculated from what is owed now. The rate can change once, and a yearly insurance is shown next to the payments
- [ ] Differentiated payments
- [x] Payments split into principal and interest
- [ ] Credit cards with a grace period
- [x] Personal debts in both directions
- [ ] Compare paying a loan off early, including saved insurance, with investing the money instead
- [x] Upcoming payments of loans
- [ ] Recurring transactions
- [x] Progress of every debt, and the payoff date of a loan

### M6. Investments

- [x] Securities, trades, dividends and coupons, entered by hand or proposed as drafts through MCP
- [x] FIFO lots, realized and unrealized profit, earnings by month
- [x] Daily prices without manual entry: official NBU fair value for government bonds, published fund prices for Inzhur
- [x] Market figures from official sources, and what the same money would have become elsewhere
- [ ] Property and land: value estimated on a date with a note on the method, updated about monthly with AI through MCP from public statistics; linked rent and costs
- [ ] Every investment side by side: invested, received, current value, yearly return. Estimates are shown apart from market prices
- [x] Portfolio allocation and money-weighted return (XIRR)
- [ ] Ukrainian government bonds, deposits, crypto
- [ ] Estimated personal income tax and military levy on investment income

### M7. Imports and integrations

- [ ] Importer interface: fetch or parse, normalize, deduplicate, review, commit
- [ ] Generic CSV/XLSX importer with saved column mappings
- [ ] Categorization rules
- [ ] First bank API, then others by actual need

The generic CSV importer can move ahead of M4 if manual entry becomes tedious.

### M8. Family access

- [ ] Real multi-user authentication and per-user MCP tokens
- [ ] Private and shared accounts
- [ ] Personal and household report views

## Tax reference to verify in M4

Collected from secondary sources in December 2026. Check against the Tax Code and the State Tax Service before use.

| Item | 2026 | 2027 |
|---|---|---|
| Minimum wage, UAH/month | 8,647 | 9,546 |
| Group 3 single tax | 5% (3% for VAT payers) | 5% (3% for VAT payers) |
| Group 3 military levy | 1% of income | 1% of income |
| Minimum ESV, UAH/month | 1,902.34 | 2,100.12 |
| Group 1 single tax, max UAH/month | to fill in | 369.10 |
| Group 2 single tax, max UAH/month | to fill in | 1,909.20 |
| Groups 1 and 2 military levy, UAH/month | to fill in | 954.60 |

Reported dates for Q4 2026, group 3: declaration by 9 February 2027, single tax and military levy by 19 February 2027. Sources disagree on the 2026 group 3 income limit, so it is deliberately left out.

## Risks

- **Entry fatigue.** The most likely way this project dies. Entry must take seconds, on a phone, and small differences are written off in one step instead of being hunted down.
- **Wrong tax figures.** Skarb is a calculator, not an adviser; results are checked against filed declarations.
- **Privacy with MCP.** Data returned by MCP tools goes to the model provider. Tools return aggregates by default.
- **Data loss.** One disk is not a backup. A second, encrypted copy must live off the Mac mini.
