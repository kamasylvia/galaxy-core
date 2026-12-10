"""股东/配股 6 表同步任务(#24).

架构照抄 fundflow(事件型)范式:
- 编排层 ``_maybe_sync_*``: ``is_synced`` 日门控 + ``mark_running`` +
  ``sync_with_retry`` + ``mark_success/failed``;单表失败不阻断其余。
- 执行层 ``_sync_table``: 取数 → 落库 → 推水位;失败 raise,不碰 state_manager。

窗口与水位(shareholder-sync-plan §4.2 + D-1 实测):
- SDK ``begin_date/end_date`` 过滤的是「报告期/变动日/公告日/上市日」列,不是统一
  的公告日(见 ``ShareholderTableSpec.filter_column``),故每次按
  ``[last+1-lookback_days, 封顶终点(+forward_days)]`` 重扫一段时间窗,靠 UPSERT 幂等。
- **每晚封顶**:数据终点 = ``min(today, 锚点 + [shareholder].nightly_max_backfill_days)``
  (锚点 = 水位,首次采集 = ``DEFAULT_FIRST_SYNC_DATE``)。水位落后时一轮只补一个窗口,
  剩余缺口次日继续——否则长断档后一轮要拉 13 年,把 00:10 链拖死。
- 水位 ``last_sync_date(sync_type, scope_key=NULL)`` **只在全部批次成功后**推进到
  **封顶后的实际完成日**(不是 ``today``);限售解禁的查询 end 前瞻 730 天,但水位
  绝不跟着飘到未来。
- 空结果:非首次 0 行属正常(窗口内无新公告)→ 推进水位;首次(水位为空)0 行
  视为故障(登录失效/口径错)→ 不推进并 raise。

红线(§8):本 job 不 login/logout、不 sys.exit、不并发 SDK 调用。
"""

import logging
import time
from dataclasses import dataclass
from datetime import date, timedelta
from functools import partial
from pathlib import Path
from typing import Any

from galaxy_core.application.scheduler.jobs._incremental_mixin import (
    IncrementalSyncMixin,
)
from galaxy_core.application.scheduler.retry_handler import sync_with_retry
from galaxy_core.application.scheduler.state_manager import SyncStateManager
from galaxy_core.database.services.adapters.shareholder_store_adapter import (
    ShareholderStoreAdapter,
)
from galaxy_core.database.services.last_sync_date_store import LastSyncDateStore
from galaxy_core.domain.value_objects import (
    SHAREHOLDER_TABLE_SPECS,
    ShareholderSyncResult,
    ShareholderTable,
    ShareholderTableSpec,
)
from galaxy_core.shared_kernel.exceptions.api import APITimeoutError, EmptyResponseError
from galaxy_core.shared_kernel.utils.config_loader import get_section
from galaxy_core.shared_kernel.utils.constants import DEFAULT_FIRST_SYNC_DATE

logger = logging.getLogger(__name__)

# 重试耗尽时的 error_message(对齐 fundflow/reference 模式)
_RETRIES_EXHAUSTED = "All retries exhausted"

# 每晚封顶的默认窗口(天):约一年量级,单轮增量最多补这么久
_DEFAULT_NIGHTLY_MAX_BACKFILL_DAYS = 365


@dataclass(frozen=True)
class SyncWindow:
    """单表本轮同步的区间与水位终点(每晚封顶后).

    - ``begin``:发给 SDK 的 begin(含 ``lookback_days`` 重扫)。
    - ``query_end``:发给 SDK 的 end(= ``watermark_end + forward_days``);
      限售解禁靠 ``forward_days`` 落「即将解禁」行。
    - ``watermark_end``:全部批次成功后水位推到的日期。封顶后的实际完成日,
      绝不超前于 ``today``(前瞻窗口不进水位)。
    - ``last``:本轮开始前的水位;``None`` 表示首次采集。
    """

    begin: int
    query_end: int
    watermark_end: date
    last: date | None


# CLI --table 的 all / 别名 → 表枚举
_TABLE_ALIASES: dict[str, ShareholderTable] = {
    "share_holder": ShareholderTable.SHARE_HOLDER,
    "holder_num": ShareholderTable.HOLDER_NUM,
    "equity_structure": ShareholderTable.EQUITY_STRUCTURE,
    "pledge": ShareholderTable.EQUITY_PLEDGE_FREEZE,
    "equity_pledge_freeze": ShareholderTable.EQUITY_PLEDGE_FREEZE,
    "restricted": ShareholderTable.EQUITY_RESTRICTED,
    "equity_restricted": ShareholderTable.EQUITY_RESTRICTED,
    "right_issue": ShareholderTable.RIGHT_ISSUE,
}

TABLE_CHOICES: tuple[str, ...] = (
    "all",
    "share_holder",
    "holder_num",
    "equity_structure",
    "pledge",
    "restricted",
    "right_issue",
)


def resolve_tables(target: str) -> list[ShareholderTable]:
    """CLI --table / 调度 target → 表列表(all = 6 表全量)."""
    if target == "all":
        return list(SHAREHOLDER_TABLE_SPECS)
    table = _TABLE_ALIASES.get(target)
    if table is None:
        raise ValueError(f"未知的股东/配股数据类型: {target}")
    return [table]


class ShareholderSyncJob(IncrementalSyncMixin):
    """股东/配股 6 表同步 job."""

    def __init__(
        self,
        state_manager: SyncStateManager,
        provider: Any,
        store: ShareholderStoreAdapter,
        last_sync_store: LastSyncDateStore,
        reference_provider: Any = None,
        db_manager: Any = None,
    ) -> None:
        self._state = state_manager
        self._provider = provider
        self._store = store
        self._last_sync_store = last_sync_store
        self._reference_provider = reference_provider
        self._db_manager = db_manager
        cfg = get_section("shareholder")
        # D-9 实测:EXTRA_STOCK_A 含 4744 只北交所(10327 只中 45%),股东数据以沪
        # 深 A 股为口径 → 默认 EXTRA_STOCK_A_SH_SZ,可配。
        self._security_type = cfg.get("security_type", "EXTRA_STOCK_A_SH_SZ")
        self._code_chunk_size = int(cfg.get("code_chunk_size", 200))
        # 每晚封顶:水位落后时单轮最多补这么多天(下轮接着补)
        self._nightly_max_backfill_days = max(
            1, int(cfg.get("nightly_max_backfill_days", _DEFAULT_NIGHTLY_MAX_BACKFILL_DAYS))
        )
        raw_cache = get_section("amazing_data").get("local_path", "./data/local_cache/")
        self._cache_dir = str(Path(raw_cache).resolve())
        if raw_cache.endswith("/"):
            self._cache_dir += "/"

    # ------------------------------------------------------------------
    # 日度入口(编排层分派)
    # ------------------------------------------------------------------
    async def run_daily(
        self,
        today: date,
        target: str = "all",
        *,
        symbols: list[str] | None = None,
        lookback_days: int | None = None,
    ) -> None:
        """日度同步:按 target 分派 6 个 _maybe_sync(单表失败不阻断其余)."""
        for table in resolve_tables(target):
            await self._maybe_sync_table(table, today, symbols=symbols, lookback_days=lookback_days)

    async def run_daily_force(
        self,
        today: date,
        target: str = "all",
        *,
        symbols: list[str] | None = None,
        lookback_days: int | None = None,
    ) -> None:
        """强制日度同步:绕过 is_synced(仍写状态机标记)."""
        for table in resolve_tables(target):
            await self._maybe_sync_table(
                table, today, force=True, symbols=symbols, lookback_days=lookback_days
            )

    # ------------------------------------------------------------------
    # 编排层
    # ------------------------------------------------------------------
    async def _maybe_sync_table(
        self,
        table: ShareholderTable,
        today: date,
        *,
        force: bool = False,
        symbols: list[str] | None = None,
        lookback_days: int | None = None,
    ) -> None:
        """门控 + mark + 重试 + mark.

        超时不重试(``no_retry_exceptions``):``wait_for`` 超时不会终止 to_thread
        里的 SDK 线程,该线程可能仍在写 ``_info_data.<dataset>``;同表立刻重试会与
        滞留线程抢同一份 SDK 状态(探针坑 #2)。
        """
        spec = SHAREHOLDER_TABLE_SPECS[table]
        sync_type = spec.sync_type
        period_id = today.strftime("%Y%m%d")
        if not force and await self._state.is_synced(sync_type, period_id):
            logger.info(f"{sync_type} {period_id} 已同步,跳过")
            return
        await self._state.mark_running(sync_type, period_id)
        success = await sync_with_retry(
            partial(
                self._sync_table,
                table,
                today,
                symbols=symbols,
                lookback_days=lookback_days,
            ),
            f"{sync_type} {period_id}",
            sync_type=sync_type,
            no_retry_exceptions=(APITimeoutError,),
        )
        if success:
            # records_synced 由执行层日志体现(与 fundflow 编排层一致降级为 0)
            await self._state.mark_success(sync_type, period_id, 0)
        else:
            await self._state.mark_failed(sync_type, period_id, _RETRIES_EXHAUSTED)

    # ------------------------------------------------------------------
    # 执行层
    # ------------------------------------------------------------------
    async def _sync_table(
        self,
        table: ShareholderTable,
        today: date,
        symbols: list[str] | None = None,
        lookback_days: int | None = None,
    ) -> int:
        """执行层:取数 → 落库 → 推水位. 失败 raise(交 sync_with_retry)."""
        spec = SHAREHOLDER_TABLE_SPECS[table]
        window = await self._resolve_window(spec, today, lookback_days)
        universe = symbols if symbols is not None else await self._universe()
        if not universe:
            raise EmptyResponseError(
                f"{spec.sync_type} universe 为空(SDK 与 stock_basic fallback 均无数据)",
                endpoint=spec.sdk_method,
            )

        result = await self._run_chunks(
            spec, universe, window.begin, window.query_end, stop_on_error=True
        )
        if result.records == 0:
            if window.last is None:
                raise EmptyResponseError(
                    f"{spec.sync_type} 首次采集 {window.begin}~{window.query_end} 全窗口 0 行"
                    f"(登录失效或口径错),不推进水位",
                    endpoint=spec.sdk_method,
                )
            logger.info(
                f"{spec.sync_type} 窗口 {window.begin}~{window.query_end} 0 行"
                f"(事件表正常态),推进水位"
            )
        # 全部批次成功才推进(失败已在 _run_chunks raise);封顶时只推到实际完成日
        await self._last_sync_store.set_last_sync_date(spec.sync_type, None, window.watermark_end)
        if window.watermark_end < today:
            logger.info(
                f"{spec.sync_type} 水位推进到封顶终点 {window.watermark_end}"
                f"(每晚最多补 {self._nightly_max_backfill_days} 天),"
                f"到 {today} 的剩余缺口下轮继续"
            )
        return result.records

    async def run_backfill(
        self,
        tables: list[ShareholderTable],
        begin: int,
        end: int,
        symbols: list[str] | None = None,
        *,
        stop_on_error: bool = False,
    ) -> list[ShareholderSyncResult]:
        """全量回填:显式 [begin, end],**不写 sync_state、不推水位**.

        回填若写日门控,当晚 00:10 链会误判「今天已同步」而跑空;水位交给回填后的
        首次日频置为 today。失败批次只记录不 raise(除非 stop_on_error)。
        """
        universe = symbols if symbols is not None else await self._universe()
        if not universe:
            raise EmptyResponseError(
                "回填 universe 为空(SDK 与 stock_basic fallback 均无数据)",
                endpoint="get_hist_code_list",
            )
        results: list[ShareholderSyncResult] = []
        for table in tables:
            spec = SHAREHOLDER_TABLE_SPECS[table]
            logger.info(
                f"{spec.sync_type} 回填 {begin}~{end} codes={len(universe)} "
                f"chunk={self._code_chunk_size}"
            )
            results.append(
                await self._run_chunks(spec, universe, begin, end, stop_on_error=stop_on_error)
            )
        return results

    async def _run_chunks(
        self,
        spec: ShareholderTableSpec,
        universe: list[str],
        begin: int,
        end: int,
        *,
        stop_on_error: bool,
    ) -> ShareholderSyncResult:
        """按 code 分批串行取数 + 每批落库(SDK 不支持并发)."""
        chunks = [
            universe[i : i + self._code_chunk_size]
            for i in range(0, len(universe), self._code_chunk_size)
        ]
        result = ShareholderSyncResult(table=spec.table, begin=begin, end=end, chunks=len(chunks))
        for idx, codes in enumerate(chunks, 1):
            started = time.monotonic()
            try:
                records = await self._provider.fetch_table(spec.table, codes, begin, end)
                saved = await self._store.save(spec.table, records)
            except Exception as e:  # noqa: BLE001 — 需按批记账后决定是否上抛
                logger.error(
                    f"{spec.sync_type} chunk {idx}/{len(chunks)} 失败"
                    f"(codes={len(codes)}): {type(e).__name__}: {e}",
                    exc_info=True,
                )
                result.failed_chunks.append(idx)
                if stop_on_error:
                    raise
                continue
            result.records += saved
            logger.info(
                f"{spec.sync_type} chunk {idx}/{len(chunks)} codes={len(codes)} "
                f"rows={len(records)} saved={saved} "
                f"elapsed={time.monotonic() - started:.1f}s"
            )
        logger.info(
            f"{spec.sync_type} 完成 {begin}~{end}: {result.chunks} 批, "
            f"{result.records} 行, 失败批 {result.failed_chunks}"
        )
        return result

    # ------------------------------------------------------------------
    # 窗口 / universe / 计划
    # ------------------------------------------------------------------
    async def _resolve_window(
        self,
        spec: ShareholderTableSpec,
        today: date,
        lookback_days: int | None = None,
    ) -> SyncWindow:
        """解析本轮 SyncWindow(含每晚封顶)— ``last`` None 表示首次采集.

        封顶:``watermark_end = min(today, anchor + nightly_max_backfill_days)``,
        锚点 = 水位;首次采集锚 ``DEFAULT_FIRST_SYNC_DATE``(无水位也要封顶,否则
        新库首轮就是 13 年)。``query_end`` 在其上加 ``forward_days``(限售解禁前瞻)。
        """
        last = await self._last_sync_store.get_last_sync_date(spec.sync_type, None)
        if last is None:
            begin = DEFAULT_FIRST_SYNC_DATE
            anchor = date(
                DEFAULT_FIRST_SYNC_DATE // 10000,
                DEFAULT_FIRST_SYNC_DATE // 100 % 100,
                DEFAULT_FIRST_SYNC_DATE % 100,
            )
        else:
            lookback = spec.lookback_days if lookback_days is None else lookback_days
            window_start = last + timedelta(days=1) - timedelta(days=lookback)
            begin = max(DEFAULT_FIRST_SYNC_DATE, int(window_start.strftime("%Y%m%d")))
            anchor = last
        watermark_end = min(today, anchor + timedelta(days=self._nightly_max_backfill_days))
        query_end = int((watermark_end + timedelta(days=spec.forward_days)).strftime("%Y%m%d"))
        return SyncWindow(begin=begin, query_end=query_end, watermark_end=watermark_end, last=last)

    async def plan(
        self,
        tables: list[ShareholderTable],
        today: date,
        symbols: list[str] | None = None,
        lookback_days: int | None = None,
    ) -> list[dict[str, Any]]:
        """dry-run 计划:只读水位,不发网络请求,不写任何状态."""
        plan: list[dict[str, Any]] = []
        for table in tables:
            spec = SHAREHOLDER_TABLE_SPECS[table]
            window = await self._resolve_window(spec, today, lookback_days)
            last = window.last
            codes = len(symbols) if symbols is not None else 0
            plan.append(
                {
                    "table": spec.table.value,
                    "sync_type": spec.sync_type,
                    "filter_column": spec.filter_column,
                    "begin": window.begin,
                    "end": window.query_end,
                    "watermark_end": int(window.watermark_end.strftime("%Y%m%d")),
                    "first_sync": last is None,
                    "codes": codes,
                    "chunks": (codes + self._code_chunk_size - 1) // self._code_chunk_size
                    if codes
                    else None,
                }
            )
        return plan

    async def _universe(self) -> list[str]:
        """沪深 A 股 universe(SDK 区间 union → stock_basic fallback)."""
        if self._reference_provider is None:
            return []

        from galaxy_core.shared_kernel.utils.universe import (
            resolve_universe_with_fallback,
        )

        yesterday = date.today() - timedelta(days=1)
        result = await resolve_universe_with_fallback(
            reference_provider=self._reference_provider,
            db_manager=self._db_manager,
            security_type=self._security_type,
            end_date=yesterday,
            local_path=self._cache_dir,
        )
        return list(result) if result else []
