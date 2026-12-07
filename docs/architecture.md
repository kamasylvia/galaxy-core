# 架构

## 数据流

```
                    ┌── 定时链(00:10 全量) ──┐
CLI(手动) ──┐       │                         ▼
            ├─→ Services ─→ ProviderPort ─→ AmazingData SDK(串行,唯一写源)
Scheduler ──┘       │           ▲
              StorePort          │内存预算分批/无效代码降级
                    │           │
                    ▼           │
              PostgreSQL「galaxy」(TimescaleDB hypertable)
                    │
        ┌───────────┼───────────┐
        ▼           ▼           ▼
   provider/     api/      galaxy-tui
(OpenBB 标准) (SQL 直读,过渡) (另仓,直连)
```

写链（`data/`）只做一件事：AmazingData → PG，带完整性语义。
读链（`provider/`）是终态唯一出口：复权/字段/口径只此一份。

## DDD 分层（`data/src/galaxy_core/`）

| 层 | 目录 | 职责 | 依赖方向 |
|---|---|---|---|
| domain | `domain/` | 值对象（`Interval`/`SecurityType`/`KlineBar`）、端口（Protocol，每个数据源一对 provider/store）、完整性/日期/周期纯函数 | 无外部依赖 |
| services | `services/` | `KlineDataService`/`CalendarDataService`/`ReferenceDataService`/`FinancialDataService`，只认端口 | → domain |
| adapters | `amazing_data/api/adapters/` + `database/services/adapters/` | SDK→async、DB→async，`asyncio.to_thread` 只许出现在此层 | → domain/services |
| application | `application/` | CLI 命令 + scheduler（含 realtime 订阅子进程） | → services（经 DI） |
| database | `database/` | 连接池/ORM 模型/CRUD/hypertable | 被 adapters 封装 |
| shared_kernel | `shared_kernel/` | 配置/Infisical/工具/异常 | 被所有层用 |

DI：`injector` 容器（`di/container.py`）管理 service/adapter 单例；
`AsyncDatabaseManager`/`AmazingDataClient` 保留 `__new__` 单例但由 DI 注入，
应用层不直接碰全局单例。

## K 线查询工作流（完整性优先）

1. 查库（`KlineStorePort`）
2. 连续性检查：库里只有交易日数据
3. 交易日历比对：按周期算应有交易日，与库数据比对找缺口
4. 只对真缺失区间调 API（`KlineProviderPort`）
5. 落库（`KlineStorePort` upsert，幂等）
6. 状态落 `sync_state`（`sync_type/period_identifier/sync_status`），`last_sync_date` 推进增量水位

## 关键模式

**Table-per-Interval**：每个周期独立 hypertable（`kline_min1`…`kline_year`），
`kline_min*` 带 `is_final`（盘中实时行 `false`，次日 00:10 定稿覆盖翻 `true`）。

**内存预算分批**（`shared_kernel/utils/chunking.py`）：不硬编码 chunk，
`chunk_size = api_batch_rows / 每symbol行数`（默认 158 万行 ≈ 2.5GB 水位）。
全量大窗口自动小批防 OOM，增量小窗口等于不分批。fundflow 用固定 `fundflow_chunk_size=100`，
财务/基础等稀疏类不分批。

**无效代码降级**：SDK 对退市/不存在代码在 month/season/year 等周期会严重卡顿。
adapter 预分类有效/无效 → 试探 1 只（10s 超时）→ 秒回则全量，超时则只用有效。

**SDK 约定**（违反必出生产事故）：
- 单例**严格串行**，`asyncio.gather` 并发 `get_*` 会卡死；并发只许在 DB 层
- 所有 `to_thread` 包 `asyncio.wait_for(api_timeout_seconds=600)`
- universe 必须走 `get_hist_code_list`（历史代码表），不用 `get_stock_list`
- 带 `is_local` 的接口首次下载全量到 `cache/`（分钟~数十分钟），之后秒回

### universe 只读探测

```python
codes = await reference_provider.get_hist_code_list(
    security_type, start_date, end_date, local_path)
```

**禁止**用 `kline … --start/--end` 单日同步来探测 universe——会推进
`last_sync_date`，导致后续回填跳过全部历史（2026-07-04 实测教训）。

## 时区语义

业务时间列与审计列都是 `TIMESTAMPTZ`，但语义不同：

| 列类 | 语义 | 例 |
|---|---|---|
| 业务列（`trade_time/trade_date/list_date`） | 北京 wall-clock 对应的 instant | `2026-07-16 00:00:00+08` |
| 审计列（`created_at/updated_at`） | UTC instant | `2026-07-16 16:10:00+00` |

写入经 `localize_cst()` 挂 CST；session 强制 `TimeZone=Asia/Shanghai`，
读出的 `.date()` 即北京日期。日志/调度触发时刻一律按北京时间解释。

## 三层包关系

- `galaxy_core`（本仓根 `pyproject.toml`，`.[openbb]` extra 拉 provider）
- `openbb-provider-amazingdata`（`provider/pyproject.toml`，OpenBB Platform 插件）
- `openbb-app`（`api/pyproject.toml`，独立 py3.13 venv，finanalyzer/api fork）

三套 venv 互不干扰；api/provider 各自 `uv sync`。
