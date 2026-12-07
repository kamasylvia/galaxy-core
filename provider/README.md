# openbb-provider-amazingdata

DB-backed A-share provider for OpenBB Platform. Reads from local TimescaleDB
(`obb_equity_historical` view, galaxy-core migration 29) — never touches the
AmazingData SDK directly.

Fetchers: `EquityHistorical`（日线，A 股/ETF/指数）, `IncomeStatement`,
`BalanceSheet`, `CashFlowStatement`, `EquityQuote`, `EquityInfo`, `EquitySearch`.

Connection: credentials `pg_host/pg_port/pg_db/pg_user/pg_password`,
defaulting to `GALAXY_PG_*` env vars (local `galaxy` DB).

```bash
pip install -e .   # or from repo root: uv pip install -e ".[openbb]"
python -c "from openbb import obb; print(obb.equity.price.historical('600000.SH', provider='amazingdata').to_df().tail())"
```

Full usage: [../docs/provider-api.md](../docs/provider-api.md).
