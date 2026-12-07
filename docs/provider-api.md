# 消费面：provider（OpenBB）与 api（HTTP）

> 终态目标：**provider 是唯一数据出口**（复权/字段/口径只此一份）。
> 现状是过渡双出口：api 暂 SQL 直读库，覆盖面做全后切 OpenBB Platform。

## provider：`openbb-provider-amazingdata`

DB-backed OpenBB Platform 插件，读本地 TimescaleDB（`obb_equity_historical` 视图，
migration 29），**不直连** AmazingData SDK。

```bash
uv pip install -e ".[openbb]"
```

连接：OpenBB credentials `pg_host/pg_port/pg_db/pg_user/pg_password`，
缺省读 `GALAXY_PG_*` 环境变量（默认本地 galaxy 库）。

### 7 个 fetcher

| OpenBB 路由 | fetcher | 数据 |
|---|---|---|
| `obb.equity.price.historical(symbol, provider="amazingdata")` | `EquityHistorical` | 日线；A 股/ETF/指数 |
| `obb.equity.fundamental.income` | `IncomeStatement` | 利润表 |
| `obb.equity.fundamental.balance` | `BalanceSheet` | 资产负债表 |
| `obb.equity.fundamental.cash` | `CashFlowStatement` | 现金流量表 |
| `obb.equity.quote` | `EquityQuote` | 最新报价 |
| `obb.equity.profile` | `EquityInfo` | 公司档案（证券简称/板块/上市日…） |
| `obb.equity.search` | `EquitySearch` | 代码/名称搜索 |

```python
from openbb import obb
obb.equity.price.historical("600000.SH", provider="amazingdata").to_df().tail()
obb.equity.fundamental.income("600000.SH", provider="amazingdata").to_df().tail()
```

symbol 格式：`600000.SH`（`.SH`/`.SZ` 后缀，见 data-reference 口径）。

## api：`openbb-app`（fork finanalyzer/api）

FastAPI `:8001`，全 `/api/*`，服务 galaxy-web 前端。独立 py3.13 venv：

```bash
cd api && uv sync
cp openbb-app.env.example .env   # 填 APP_API_KEY + GALAXY_PG_*
uv run openbb-build              # 必跑:provider 枚举重建(装/升级 provider 后重跑)
uv run uvicorn openbb_app.main:app --port 8001
```

鉴权：`Authorization: Bearer $APP_API_KEY`。

### 15 个 cn widgets（`/api/v1/cn/*`）

| 端点 | 说明 |
|---|---|
| `quote?ticker=` | 最新报价 |
| `prices?ticker=` | 历史行情 |
| `candles?ticker=` | K 线（图表） |
| `tickers` | 代码表 |
| `income/balance/cash_flow?ticker=&period=&limit=` | 三表 |
| `financial_data?ticker=` | 财务综合 |
| `key_metrics?ticker=` | 关键指标 |
| `lhb?ticker=` | 龙虎榜 |
| `block_trade?ticker=` | 大宗交易 |
| `margin?ticker=` | 两融 |
| `industry_valuation?ticker=` | 行业估值 |
| `sector_flow` | 板块资金流 |
| `news?ticker=` | 新闻 |

`ticker` 用纯数字（如 `600325`）。

```bash
curl -H "Authorization: Bearer $APP_API_KEY" 'localhost:8001/api/v1/cn/quote?ticker=600325'
```

### TradingView UDF（`/api/v1/udf/*`）

`config` / `search` / `symbols` 三端点，供 TradingView 图表库直连。
另有 `portfolio`/`dashboard`（本地 SQLite 持仓）与 `proxy`/`agents`/`charts` 透传路由，
均为 finanalyzer 上游能力，适配层未改语义。

## 上游跟踪约定（api fork）

- 只做数据层适配（galaxy 库直读 + cn widgets），不重写上游逻辑。
- 上游升级时：合上游 → `uv run openbb-build` → 跑 api 自带 tests → 冒烟 quote 端点。
