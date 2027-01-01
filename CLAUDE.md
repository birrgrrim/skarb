# Skarb

Self-hosted personal finance tracker. See `docs/PLAN.md` for scope, architecture and milestones, and `README.md` for commands.

## This repository is public

- Never commit financial data, statements, secrets, or details of the owner's network, machines or finances. This also applies to issues, pull requests and commit messages.
- Use invented data in tests and examples.
- Machine-specific notes belong in `docs/local/` (not tracked).

## Language

Code, comments, documentation, commits, issues and pull requests are in English.

## Architecture rules

- Money is never a float: integer minor units plus a currency code. Quantities, prices and FX rates are decimal strings.
- Write transactions only through `skarb.ledger`, which keeps postings summing to zero and checks ownership.
- A positive posting is a debit: expenses and incoming money are positive; income, outgoing money and new debt are negative.
- Spending on a credit card is an expense against a liability account. Paying the card off is a transfer, not an expense.
- Record, change and delete everyday operations through `skarb.entries`. It also keeps balance checks (`skarb.balances`) true: a check is a fact, and its correction is recalculated from it.
- Everyday operations are described in `skarb.operations`. A `rate` there always means UAH per one unit of the foreign currency.
- Exchanges are recorded at the rate actually used, so a foreign account's UAH total can differ from its current value. That difference is the exchange gain or loss.
- Raise `DomainError` or `NotFoundError` for mistakes the user can fix. The API turns them into 400 and 404.
- Tax rates and limits are dated rows (`tax_rules`), never constants in code. Tax is calculated for each quarter and for the year to date. Both are rounded to the nearest kopiyka, like in the Diia app. Each foreign receipt is rounded up at the NBU rate (the ledger rounds to the nearest), and payments cover the oldest quarter first. Payments are recognised by `tax_kind` of their category, not by its name.
- Expenses that someone else pays back carry a tag with `is_reimbursed`. Reports can leave them out; balances and taxes never do.
- Business logic lives in service functions shared by REST and MCP. Routers stay thin.
- Every top-level entity has a `user_id`.
- MCP tools (`skarb.mcp_server`) never write anything but drafts (`skarb.drafts`), and only with a key that allows it. Recording a draft is up to the owner, through the REST API. A draft can also replace a recorded operation (`transaction_id`); nothing can be deleted this way. Raw SQL (`skarb.sql`) sees only the tables in `TABLES`: a new table is added there or stays private on purpose.

- Securities live beside the ledger: `security_events` holds every purchase, sale, dividend, coupon and tax since the first purchase, for tax returns. Write them only through `skarb.trades`. `skarb.investments` calculates what they are worth and have earned.
- Money moved to a broker and back is only a transfer in the ledger, and the investment pages show it from there. An account with `holds_securities` is worth its balance plus what it gained, and cannot be checked by hand.
- Prices (`skarb.quotes`) are fetched and stored by day. Funds use the net asset value. A source is asked only for missing days, at most once a day.

- Market figures (`skarb.market_sources`) come from official sources only: the NBU and FRED. A new one is a function in `SOURCES`. The NBU dates a month by the day after it. `skarb.market` compares own investments with the same money put elsewhere on the same days.

- Debts (`skarb.debts`) are accounts with the purpose `debt`: a liability is what the owner owes, an asset is what others owe to the owner. The payment calendar of a loan is never stored. It is calculated from the terms (`loan_terms`) and what is owed now, with interest over a year of 360 days.

## Database

- Create a migration from `backend/`: `uv run alembic revision --autogenerate --rev-id 0002 -m "add accounts"`. Use the next sequential ID and review the result.
- Migrations run with foreign keys off, because batch mode recreates tables. `migrations/env.py` checks integrity before committing.
- Never copy a live database with `cp`. Use `skarb.backup`. Its file names carry the schema revision and the time, and the scripts in `deploy/` depend on that.

## Frontend

- `frontend/openapi.json` and `frontend/src/lib/api/` are generated. After an API change run `make api-types` and commit the result.
- Sections and their pages are listed in `src/lib/sections.ts`. A page that is not ready shows `ComingSoon`.
- The report (`/report`) is one page for any period. PDF is the same page printed by the browser: `print:` classes hide the rest, and a month must fit on two sheets.
- `HistoryView` is the shared page for the history of one thing: a category, an account or an asset now, debts later.
- The site never reads bank or broker statements. An assistant turns them into drafts through MCP.
- SvelteKit 3: configuration lives in `vite.config.ts`, and library imports use `#lib/...`.

- Reports count only income and expense categories. Transfers and balance corrections never appear in them.
- The cash flow follows accounts with the purpose `everyday`. Moving money to `investment` or `debt` accounts is a step of its own. The parts always add up to the closing balance: `other` takes what is left.
- Net worth (`skarb.net_worth`) is known from the end of the month with the first balance check. Older transactions, such as income kept for taxes, are not the whole picture.
- Totals can be shown in USD (`skarb.valuation`): every day is converted at its own NBU rate. Taxes are always in UAH.

## Workflow

- Work is tracked in GitHub milestones and issues. Branch, open a pull request, wait for CI.
- The owner tests and merges pull requests. Never merge them automatically.
- Run `make check test` before committing.
