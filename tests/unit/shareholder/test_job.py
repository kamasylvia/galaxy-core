"""ShareholderSyncJob 单元测试(窗口/分批/水位/空结果/超时不重试)."""

from datetime import date, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest
from galaxy_core.application.scheduler.jobs.shareholder_sync_job import (
    ShareholderSyncJob,
    resolve_tables,
)
from galaxy_core.domain.value_objects import (
    SHAREHOLDER_TABLE_SPECS,
    ShareholderRecord,
    ShareholderTable,
)
from galaxy_core.shared_kernel.exceptions.api import (
    APITimeoutError,
    EmptyResponseError,
)

TODAY = date(2026, 12, 10)
FIRST_SYNC_DATE = date(2013, 1, 1)


def _capped(last: date, days: int = 365) -> date:
    """每晚封顶后的水位终点 = min(today, last + 窗口)."""
    return min(TODAY, last + timedelta(days=days))


@pytest.fixture(autouse=True)
def _patch_retry_sleep(monkeypatch):
    """patch sync_with_retry 的 sleep,避免重试测试真实等待."""
    monkeypatch.setattr(
        "galaxy_core.application.scheduler.retry_handler.asyncio.sleep", AsyncMock()
    )


def _record(symbol: str = "600000.SH") -> ShareholderRecord:
    return ShareholderRecord(symbol=symbol, fields={"ann_date": "20240101"})


@pytest.fixture
def state() -> MagicMock:
    s = MagicMock()
    s.is_synced = AsyncMock(return_value=False)
    s.mark_running = AsyncMock()
    s.mark_success = AsyncMock()
    s.mark_failed = AsyncMock()
    return s


@pytest.fixture
def last_sync() -> MagicMock:
    s = MagicMock()
    s.get_last_sync_date = AsyncMock(return_value=None)
    s.set_last_sync_date = AsyncMock()
    return s


@pytest.fixture
def provider() -> MagicMock:
    p = MagicMock()
    p.fetch_table = AsyncMock(return_value=[_record()])
    return p


@pytest.fixture
def store() -> MagicMock:
    s = MagicMock()

    async def _save(table, records):
        return len(records)

    s.save = AsyncMock(side_effect=_save)
    return s


@pytest.fixture
def job(state, last_sync, provider, store) -> ShareholderSyncJob:
    return ShareholderSyncJob(
        state_manager=state,
        provider=provider,
        store=store,
        last_sync_store=last_sync,
    )


class TestDispatch:
    def test_resolve_tables(self):
        assert set(resolve_tables("all")) == set(ShareholderTable)
        assert resolve_tables("pledge") == [ShareholderTable.EQUITY_PLEDGE_FREEZE]
        assert resolve_tables("restricted") == [ShareholderTable.EQUITY_RESTRICTED]
        with pytest.raises(ValueError):
            resolve_tables("nope")

    @pytest.mark.asyncio
    async def test_run_daily_covers_six_tables(self, job, state, provider):
        await job.run_daily(TODAY, symbols=["600000.SH"])
        assert provider.fetch_table.await_count == len(SHAREHOLDER_TABLE_SPECS)
        assert state.mark_success.await_count == len(SHAREHOLDER_TABLE_SPECS)
        seen = {call.args[0] for call in provider.fetch_table.await_args_list}
        assert seen == set(ShareholderTable)

    @pytest.mark.asyncio
    async def test_is_synced_skips(self, job, state, provider):
        state.is_synced = AsyncMock(return_value=True)
        await job.run_daily(TODAY, target="holder_num", symbols=["600000.SH"])
        provider.fetch_table.assert_not_awaited()
        state.mark_running.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_force_bypasses_gate(self, job, state, provider):
        state.is_synced = AsyncMock(return_value=True)
        await job.run_daily_force(TODAY, target="holder_num", symbols=["600000.SH"])
        provider.fetch_table.assert_awaited_once()
        state.mark_success.assert_awaited_once()


class TestWindow:
    @pytest.mark.asyncio
    async def test_first_sync_uses_default_start_and_is_capped(self, job, provider, last_sync):
        """首次采集(水位空)锚 20130101,同样封顶——否则新库首轮就是 13 年."""
        await job._sync_table(ShareholderTable.SHARE_HOLDER, TODAY, ["600000.SH"])
        args = provider.fetch_table.await_args
        capped = _capped(FIRST_SYNC_DATE)
        assert args.args[2] == 20130101
        assert args.args[3] == int(capped.strftime("%Y%m%d"))
        last_sync.set_last_sync_date.assert_awaited_once_with(
            "shareholder_share_holder", None, capped
        )

    @pytest.mark.asyncio
    async def test_incremental_window_uses_table_lookback(self, job, provider, last_sync):
        last = date(2026, 12, 1)
        last_sync.get_last_sync_date = AsyncMock(return_value=last)
        await job._sync_table(ShareholderTable.SHARE_HOLDER, TODAY, ["600000.SH"])
        expected_begin = int((last + timedelta(days=1) - timedelta(days=180)).strftime("%Y%m%d"))
        assert provider.fetch_table.await_args.args[2] == expected_begin

    @pytest.mark.asyncio
    async def test_lookback_override(self, job, provider, last_sync):
        last = date(2026, 12, 1)
        last_sync.get_last_sync_date = AsyncMock(return_value=last)
        await job._sync_table(ShareholderTable.RIGHT_ISSUE, TODAY, ["600000.SH"], lookback_days=7)
        expected_begin = int((last + timedelta(days=1) - timedelta(days=7)).strftime("%Y%m%d"))
        assert provider.fetch_table.await_args.args[2] == expected_begin

    @pytest.mark.asyncio
    async def test_restricted_forward_applies_on_capped_end(self, job, provider, last_sync):
        """前瞻 730 天加在封顶终点上;水位 = 封顶终点(不随前瞻飘到未来)."""
        last = date(2024, 1, 1)
        last_sync.get_last_sync_date = AsyncMock(return_value=last)
        await job._sync_table(ShareholderTable.EQUITY_RESTRICTED, TODAY, ["600000.SH"])
        capped = _capped(last)
        assert capped < TODAY  # 本轮被封顶,不是 today
        assert provider.fetch_table.await_args.args[3] == int(
            (capped + timedelta(days=730)).strftime("%Y%m%d")
        )
        last_sync.set_last_sync_date.assert_awaited_once_with(
            "shareholder_equity_restricted", None, capped
        )


class TestNightlyCap:
    """每晚封顶:水位落后时单轮最多补 nightly_max_backfill_days 天."""

    @pytest.mark.asyncio
    async def test_cross_year_split_when_watermark_far_behind(self, job, provider, last_sync):
        """水位 2025-01-20 + 365 天跨年到 2026-01-20 < today → 本轮只到 2026-01-20."""
        last = date(2025, 1, 20)
        last_sync.get_last_sync_date = AsyncMock(return_value=last)
        await job._sync_table(ShareholderTable.SHARE_HOLDER, TODAY, ["600000.SH"])
        args = provider.fetch_table.await_args
        capped = date(2026, 1, 20)
        expected_begin = int((last + timedelta(days=1) - timedelta(days=180)).strftime("%Y%m%d"))
        assert args.args[2] == expected_begin
        assert args.args[3] == int(capped.strftime("%Y%m%d"))
        last_sync.set_last_sync_date.assert_awaited_once_with(
            "shareholder_share_holder", None, capped
        )

    @pytest.mark.asyncio
    async def test_remaining_gap_smaller_than_window_ends_today(self, job, provider, last_sync):
        """剩余缺口 < 窗口 → end = 水位 = today(不切分)."""
        last = date(2026, 1, 20)
        last_sync.get_last_sync_date = AsyncMock(return_value=last)
        await job._sync_table(ShareholderTable.RIGHT_ISSUE, TODAY, ["600000.SH"])
        assert provider.fetch_table.await_args.args[3] == int(TODAY.strftime("%Y%m%d"))
        last_sync.set_last_sync_date.assert_awaited_once_with(
            "shareholder_right_issue", None, TODAY
        )

    @pytest.mark.asyncio
    async def test_next_night_continues_from_capped_watermark(self, job, provider, last_sync):
        """下一轮从封顶后的水位继续,逐夜追平到 today."""
        last_sync.get_last_sync_date = AsyncMock(side_effect=[date(2025, 1, 20), date(2026, 1, 20)])
        await job._sync_table(ShareholderTable.HOLDER_NUM, TODAY, ["600000.SH"])
        await job._sync_table(ShareholderTable.HOLDER_NUM, TODAY, ["600000.SH"])
        ends = [call.args[3] for call in provider.fetch_table.await_args_list]
        assert ends == [20260120, int(TODAY.strftime("%Y%m%d"))]

    @pytest.mark.asyncio
    async def test_failed_chunk_keeps_watermark_on_capped_run(
        self, job, provider, last_sync, state
    ):
        """封顶轮次里只要有批次失败,水位不推进(仍守「全部成功才推进」)."""
        last_sync.get_last_sync_date = AsyncMock(return_value=date(2025, 1, 20))
        provider.fetch_table = AsyncMock(side_effect=RuntimeError("chunk boom"))
        await job._maybe_sync_table(ShareholderTable.SHARE_HOLDER, TODAY, symbols=["600000.SH"])
        last_sync.set_last_sync_date.assert_not_awaited()
        state.mark_failed.assert_awaited_once()

    def test_window_days_read_from_config(self, monkeypatch, state, last_sync, provider, store):
        """[shareholder].nightly_max_backfill_days 生效(封顶天数从配置读)."""
        from galaxy_core.application.scheduler.jobs import shareholder_sync_job as mod

        monkeypatch.setattr(mod, "get_section", lambda *a, **k: {"nightly_max_backfill_days": 45})
        job = ShareholderSyncJob(
            state_manager=state,
            provider=provider,
            store=store,
            last_sync_store=last_sync,
        )
        assert job._nightly_max_backfill_days == 45

    def test_window_days_default_when_config_missing(
        self, monkeypatch, state, last_sync, provider, store
    ):
        """配置缺键 → 缺省 365 天."""
        from galaxy_core.application.scheduler.jobs import shareholder_sync_job as mod

        monkeypatch.setattr(mod, "get_section", lambda *a, **k: {})
        job = ShareholderSyncJob(
            state_manager=state,
            provider=provider,
            store=store,
            last_sync_store=last_sync,
        )
        assert job._nightly_max_backfill_days == 365


class TestChunking:
    @pytest.mark.asyncio
    async def test_codes_chunked_by_200(self, job, provider):
        codes = [f"{600000 + i}.SH" for i in range(450)]
        await job._sync_table(ShareholderTable.HOLDER_NUM, TODAY, codes)
        sizes = [len(call.args[1]) for call in provider.fetch_table.await_args_list]
        assert sizes == [200, 200, 50]

    @pytest.mark.asyncio
    async def test_chunk_failure_stops_and_keeps_watermark(self, job, provider, last_sync, state):
        codes = [f"{600000 + i}.SH" for i in range(450)]
        provider.fetch_table = AsyncMock(side_effect=[[_record()], RuntimeError("chunk boom")])
        await job._maybe_sync_table(ShareholderTable.HOLDER_NUM, TODAY, symbols=codes)
        last_sync.set_last_sync_date.assert_not_awaited()
        state.mark_failed.assert_awaited_once()


class TestEmptySemantics:
    @pytest.mark.asyncio
    async def test_empty_non_first_advances_watermark(self, job, provider, last_sync):
        provider.fetch_table = AsyncMock(return_value=[])
        last_sync.get_last_sync_date = AsyncMock(return_value=date(2026, 12, 1))
        await job._sync_table(ShareholderTable.RIGHT_ISSUE, TODAY, ["600000.SH"])
        last_sync.set_last_sync_date.assert_awaited_once_with(
            "shareholder_right_issue", None, TODAY
        )

    @pytest.mark.asyncio
    async def test_empty_first_sync_raises(self, job, provider, last_sync, state):
        provider.fetch_table = AsyncMock(return_value=[])
        await job._maybe_sync_table(ShareholderTable.RIGHT_ISSUE, TODAY, symbols=["600000.SH"])
        last_sync.set_last_sync_date.assert_not_awaited()
        # 首次空窗口抛 EmptyResponseError → 编排层 mark_failed
        state.mark_failed.assert_awaited_once()


class TestTimeoutNoRetry:
    @pytest.mark.asyncio
    async def test_timeout_fails_without_retry(self, job, provider, state):
        provider.fetch_table = AsyncMock(
            side_effect=APITimeoutError(endpoint="get_holder_num", timeout_duration=600)
        )
        await job._maybe_sync_table(ShareholderTable.HOLDER_NUM, TODAY, symbols=["600000.SH"])
        assert provider.fetch_table.await_count == 1
        state.mark_failed.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_retry_receives_sync_type_and_fatal_types(self, monkeypatch, job, state):
        captured: dict = {}

        async def fake_retry(func, name, *args, **kwargs):
            captured.update(kwargs)
            return True

        monkeypatch.setattr(
            "galaxy_core.application.scheduler.jobs.shareholder_sync_job.sync_with_retry",
            fake_retry,
        )
        await job._maybe_sync_table(ShareholderTable.EQUITY_PLEDGE_FREEZE, TODAY)
        assert captured["sync_type"] == "shareholder_equity_pledge_freeze"
        assert captured["no_retry_exceptions"] == (APITimeoutError,)


class TestPlanAndBackfill:
    @pytest.mark.asyncio
    async def test_plan_lists_all_tables_without_requests(self, job, provider):
        plan = await job.plan(list(SHAREHOLDER_TABLE_SPECS), TODAY)
        assert len(plan) == 6
        assert all(row["sync_type"].startswith("shareholder_") for row in plan)
        assert all(row["first_sync"] is True for row in plan)
        assert all(row["chunks"] is None for row in plan)
        provider.fetch_table.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_plan_chunks_with_symbol(self, job):
        plan = await job.plan([ShareholderTable.HOLDER_NUM], TODAY, ["600000.SH"])
        assert plan[0]["codes"] == 1
        assert plan[0]["chunks"] == 1

    @pytest.mark.asyncio
    async def test_backfill_does_not_touch_state_or_watermark(self, job, state, last_sync):
        results = await job.run_backfill(
            [ShareholderTable.HOLDER_NUM], 20130101, 20241231, ["600000.SH"]
        )
        assert results[0].records == 1
        assert results[0].begin == 20130101
        state.mark_running.assert_not_awaited()
        state.mark_success.assert_not_awaited()
        last_sync.set_last_sync_date.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_backfill_records_failed_chunks(self, job, provider):
        provider.fetch_table = AsyncMock(side_effect=RuntimeError("boom"))
        results = await job.run_backfill(
            [ShareholderTable.HOLDER_NUM], 20130101, 20241231, ["600000.SH"]
        )
        assert results[0].failed_chunks == [1]

    @pytest.mark.asyncio
    async def test_backfill_without_universe_raises(self, job):
        with pytest.raises(EmptyResponseError):
            await job.run_backfill([ShareholderTable.HOLDER_NUM], 20130101, 20241231)


class TestUniverse:
    @pytest.mark.asyncio
    async def test_universe_from_reference_provider(self, state, last_sync, provider, store):
        reference = MagicMock()
        reference.get_hist_code_list = AsyncMock(return_value=["600000.SH", "000001.SZ"])
        job = ShareholderSyncJob(
            state_manager=state,
            provider=provider,
            store=store,
            last_sync_store=last_sync,
            reference_provider=reference,
        )
        universe = await job._universe()
        assert universe == ["600000.SH", "000001.SZ"]
