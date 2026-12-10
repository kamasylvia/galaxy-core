# CLI 参考（`galaxy-core`）

> 7 个命令：5 个手动同步 + `scheduler` + `init-db`。
> 全局约定：日志落 `logs/{YYYYMMDD}/{HHMMSS}.log`（北京时间，一进程一文件）；
> 手动补数**必须先停 scheduler**（`systemctl --user stop galaxy-core`），SDK 单例不并发。

## `init-db` — 建表/迁移

```bash
galaxy-core init-db [--recreate]
```

运行 `alembic upgrade head` + 创建 TimescaleDB hypertables。
`--recreate` 删库重建，**会丢数据**，仅空库/重建用。

## `kline` — K 线同步

```bash
galaxy-core kline <symbol|security_type> [--interval I ...] [--start S] [--end E] [--auto]
```

| 参数 | 说明 |
|---|---|
| 位置参数 | 单标的（如 `600000.SH`）或证券类型（`SH_A`/`EXTRA_ETF` 等批量） |
| `--interval` | 不传=日/周/月/季/年；可多选：`min1 min3 min5 min10 min15 min30 min60 min120 day week month season year` |
| `--start/--end` | 精度随周期：年线 `YYYY`、月/季 `YYYYMM`、日/周 `YYYYMMDD`、小时 `YYYYMMDDHH`、分钟 `YYYYMMDDHHMM`。省略 start=默认起始（20130101）、省略 end=同步到 T-1 |
| `--auto` | 上市日→T-1 智能同步，与 start/end 互斥 |

```bash
galaxy-core kline 600000.SH --interval day --start 20230101 --end 20231231
galaxy-core kline EXTRA_ETF --interval day week
galaxy-core kline 600000.SH --interval min1 --start 202410220930 --end 202410221500
```

注意：month/season/year 拒绝 8 位日期（要 `YYYYMM`）；不确定就别传 `--start`，
让 `resolve_default_start_date_for_interval` 按周期自动推精度。

## `calendar` — 交易日历

```bash
galaxy-core calendar [--start-year 2010] [--end-year 2026]
```

全市场共用一张日历（无 `market` 字段，`trade_date` 唯一）。scheduler 每年
12/20-12/31 自动同步下一年；手动命令用于回填历史年份。

## `financial` — 财务数据

```bash
galaxy-core financial --type {balance_sheet,cash_flow,income,profit_express,profit_notice,dividend}
                      [--symbol 600000.SH] [--start YYYYMMDD] [--end YYYYMMDD] [--full-refresh]
```

不传 `--symbol` = 全 A 股。`--full-refresh` 覆盖最近 3 年。
dividend 的报告期是公告日（非季度末），回填窗口按公告日理解。

## `index` — 指数数据

```bash
galaxy-core index --target {daily,dimensions,all} --source {exchange,industry,both}
                  [--date YYYYMMDD] [--force]
```

- `--target daily`：日度行情/权重（紧跟 K 线 day）；`dimensions`：成分股（周度）+ 基本信息（月度）
- `--source exchange`：交易所指数；`industry`：行业指数（基本信息+成分股+日行情+权重）
- `--date`：回补指定交易日；`--force`：绕过 `is_synced` 幂等重跑（仍写状态标记）

## `fundflow` — 资金流向

```bash
galaxy-core fundflow --target {sector,longhu,block,margin,all}
                     [--date YYYYMMDD] [--force]
```

- `sector`：板块资金流（akshare，当日快照）；`longhu` 龙虎榜 / `block` 大宗 / `margin` 两融汇总+明细（AmazingData）
- `--date`/`--force` 语义同 `index`

## `shareholder` — 股东/配股数据
```bash
galaxy-core shareholder --table {all,share_holder,holder_num,equity_structure,pledge,restricted,right_issue}
                        [--symbol 600000.SH] [--start YYYYMMDD] [--end YYYYMMDD]
                        [--lookback-days N] [--force] [--dry-run] [--allow-concurrent]
```
- 不传 `--start`：与夜间调度同参数（读水位），写 `sync_state` 并推进水位；
  **单轮有每晚封顶** `[shareholder].nightly_max_backfill_days`（默认 365 天）：
  终点 = `min(today, 水位 + 窗口)`，水位只推到实际完成日，剩余缺口次日继续
- 传 `--start`（**回填模式**）：显式区间，**不写 `sync_state`、不推进水位**（避免把日门控
  污染成「今天已同步」而让当晚链跑空）
- `--dry-run`：只读水位并打印区间/批数，不发请求、不写状态（无需停调度器）
- `--symbol`：单票验证/排障；省略 = 全市场 universe（`[shareholder].security_type`）
- **代码护栏**：默认检测到 `data/logs/scheduler.pid` 存活的调度器就拒绝执行并提示
  `systemctl --user stop galaxy-core.service`（AM 单会话互踢会让 scheduler 静默 exit 0）；
  `--allow-concurrent` 才可绕过。回填/增量都必须停调度器。

## `scheduler` — 自动同步守护

```bash
galaxy-core scheduler [--env dev] [--replace]
```

前台启动调度器；生产用 systemd 守护（见 [scheduler.md](scheduler.md)）。
`--replace`：已有实例运行时 SIGTERM 旧实例再启动（先校验是本调度器进程，
防 PID 复用误杀；见 `--replace` 的 `_is_our_process` 校验）。

## 常用组合

```bash
# 补某交易日全品类（停 scheduler 后执行）
galaxy-core kline EXTRA_ETF --interval day --start 20241022 --end 20241022
galaxy-core index --target all --source both --date 20241022
galaxy-core fundflow --target all --date 20241022

# 查库连通（走 resolve_db_host）
uv run alembic current
```
