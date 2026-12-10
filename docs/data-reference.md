# 数据字典（galaxy 库）

> 41 张业务表 + 系统表。全部英文表名（migration 28 回迁），hypertable 按周期/日期分区。

## 表清单

**K 线**（Table-per-Interval，各表 `(symbol, trade_time)` 唯一）：

| 表 | 周期 | `trade_time` 类型 |
|---|---|---|
| `kline_day/week/month/season/year` | 日/周/月/季/年 | `Date`（北京日期） |
| `kline_min1/min3/min5/min10/min15/min30/min60/min120` | 分钟 | naive `DateTime`（北京 wall-clock）+ `is_final` |

分钟线 `is_final`：盘中 realtime 写 `false`（未闭合），次日 00:10 定稿覆盖写 `true`。
OHLCV 为 `Numeric`，`volume` 为 `BigInteger`。

**基础与复权**：

| 表 | 内容 |
|---|---|
| `stock_basic` | 证券基础信息（`symbol` 主键，`security_name/type`，`list_date/delist_date`） |
| `backward_factor` | 后复权因子（`symbol+trade_date` 主键，`factor`） |
| `trading_calendar` | 全市场共用交易日历（`trade_date` 唯一，无 `market` 列） |

**财务**（`reporting_period` 为 `Date` 主键；dividend 的是公告日，非季度末）：

| 表 | 内容 |
|---|---|
| `income` / `balance_sheet` / `cash_flow` | 利润表/资产负债表/现金流量表 |
| `profit_express` / `profit_notice` | 业绩快报/业绩预告 |
| `dividend` | 分红（公告日口径） |

**资金流向**：

| 表 | 内容 | 来源 |
|---|---|---|
| `long_hu_bang` | 龙虎榜（`flow_mark` 为 text） | AmazingData |
| `block_trading` | 大宗交易 | AmazingData |
| `margin_summary_daily` | 两融汇总（市场级） | AmazingData |
| `margin_detail_daily` | 两融明细（per-symbol） | AmazingData |
| `akshare_sector_fund_flow_daily` | 板块资金流（当日快照） | akshare |

**股东 / 配股**（#24，2026-12-10；SDK 窗口过滤列见 `domain/value_objects.py::SHAREHOLDER_TABLE_SPECS`）：

| 表 | 内容 | 冲突键 |
|---|---|---|
| `share_holder` | 十大股东（季度报告期） | symbol + holder_enddate + holder_name + holder_type |
| `holder_num` | 股东户数 | symbol + holder_enddate |
| `equity_structure` | 股本结构（54 列全量） | symbol + change_date |
| `equity_pledge_freeze` | 股权质押/冻结 | `row_hash`（自然键不唯一且含 NULL） |
| `equity_restricted` | 限售解禁（`list_date` 可为未来日，查询前瞻 730 天） | `row_hash`（同上） |
| `right_issue` | 配股（30 列全量） | symbol + rightsissue_year + ann_date |

**指数**：

| 表 | 内容 |
|---|---|
| `index_constituent` / `index_weight` | 交易所指数成分股/权重（权重暂停同步：AM 2026-05-14 起停供） |
| `industry_base_info` / `industry_constituent` | 行业基本信息/成分股 |
| `industry_daily` / `industry_weight` | 行业日行情/权重 |

**系统表**：`sync_state`（同步状态机：`sync_type/period_identifier/sync_status/records_synced/retry_count`）、
`last_sync_date`（各表增量水位）。

**视图**：`obb_equity_historical`（migration 29，provider 读口）。

## 代码口径

- `symbol`：`600000.SH` / `000001.SZ`（`.SH`/`.SZ` 后缀）；api 的 `ticker` 参数用纯数字（`600325`）。
- `security_type`：单市场码（`SZ_A` 等）；写入端 `expand_security_type` 已恒等化。
- 证券类型批量参数：`EXTRA_ETF`（沪深 ETF）、`EXTRA_STOCK_A`（A 股）、`EXTRA_INDEX_A`（指数）。

## 复权

库里 K 线是**不复权**价。复权用 `backward_factor.factor`：

```sql
SELECT k.trade_time, k.close * f.factor AS adj_close
FROM kline_day k JOIN backward_factor f USING (symbol, trade_date)
WHERE k.symbol = '600000.SH' ORDER BY 1;
```

（`trade_date` vs `trade_time` 列名按表对齐；provider 终态统一做复权，见 provider-api 单出口目标。）

## 时区

见 [architecture.md](architecture.md#时区语义)：业务列=北京 wall-clock instant，
审计列=UTC instant，session `TimeZone=Asia/Shanghai`。

## 字段命名

`symbol`（内部）/`code`（API 层由 adapter 映射）、`list_date`（非 `list_day`）、
布尔状态带 `_sec` 后缀。全文见 [naming-conventions.md](naming-conventions.md)。
