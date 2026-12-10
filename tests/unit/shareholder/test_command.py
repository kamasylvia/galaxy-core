"""shareholder 命令处理单元测试(含「停 scheduler」护栏)."""

from datetime import date
from unittest.mock import AsyncMock

import pytest
from galaxy_core.application.shareholder.command import (
    handle_shareholder_command_async,
    scheduler_running_pid,
)
from galaxy_core.domain.value_objects import ShareholderTable

from tests.unit.shareholder.conftest import make_args


class TestSchedulerGuard:
    """回填/增量必须停调度器(shareholder-sync-plan §4.5)."""

    @pytest.mark.asyncio
    async def test_refuses_when_scheduler_running(self, monkeypatch, mock_shareholder_job):
        monkeypatch.setattr(
            "galaxy_core.application.shareholder.command.scheduler_running_pid",
            lambda: 4321,
        )
        args = make_args(table="holder_num", allow_concurrent=False)
        rc = await handle_shareholder_command_async(args, mock_shareholder_job)
        assert rc == 1
        mock_shareholder_job.run_daily.assert_not_awaited()
        mock_shareholder_job.run_backfill.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_allow_concurrent_bypasses_guard(self, monkeypatch, mock_shareholder_job):
        monkeypatch.setattr(
            "galaxy_core.application.shareholder.command.scheduler_running_pid",
            lambda: 4321,
        )
        args = make_args(table="holder_num", allow_concurrent=True)
        rc = await handle_shareholder_command_async(args, mock_shareholder_job)
        assert rc == 0
        mock_shareholder_job.run_daily.assert_awaited_once()

    def test_scheduler_running_pid_reads_pid_file(self, monkeypatch, tmp_path):
        """磁盘无 pid 文件 → None;坏内容 → None."""
        monkeypatch.setattr(
            "galaxy_core.application.shareholder.command.SCHEDULER_PID_FILE",
            tmp_path / "scheduler.pid",
        )
        assert scheduler_running_pid() is None
        (tmp_path / "scheduler.pid").write_text("not-a-pid")
        assert scheduler_running_pid() is None
        # 不存在的 PID(不会被 kill(0) 命中)
        (tmp_path / "scheduler.pid").write_text("999999999")
        assert scheduler_running_pid() is None


class TestIncrementalMode:
    @pytest.mark.asyncio
    async def test_default_calls_run_daily(self, mock_shareholder_job):
        args = make_args(table="holder_num")
        rc = await handle_shareholder_command_async(args, mock_shareholder_job)
        assert rc == 0
        mock_shareholder_job.run_daily.assert_awaited_once()
        mock_shareholder_job.run_daily_force.assert_not_awaited()
        _, kwargs = mock_shareholder_job.run_daily.call_args
        assert kwargs["target"] == "holder_num"
        assert kwargs["symbols"] is None

    @pytest.mark.asyncio
    async def test_force_calls_run_daily_force(self, mock_shareholder_job):
        args = make_args(table="pledge", force=True)
        rc = await handle_shareholder_command_async(args, mock_shareholder_job)
        assert rc == 0
        mock_shareholder_job.run_daily_force.assert_awaited_once()
        mock_shareholder_job.run_daily.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_symbol_and_lookback_passed_through(self, mock_shareholder_job):
        args = make_args(table="restricted", symbol="600000.SH", lookback_days=45)
        rc = await handle_shareholder_command_async(args, mock_shareholder_job)
        assert rc == 0
        _, kwargs = mock_shareholder_job.run_daily.call_args
        assert kwargs["symbols"] == ["600000.SH"]
        assert kwargs["lookback_days"] == 45

    @pytest.mark.asyncio
    async def test_job_exception_returns_1(self, mock_shareholder_job):
        mock_shareholder_job.run_daily.side_effect = RuntimeError("boom")
        args = make_args(table="holder_num")
        rc = await handle_shareholder_command_async(args, mock_shareholder_job)
        assert rc == 1

    @pytest.mark.asyncio
    async def test_missing_job_returns_1(self):
        args = make_args(table="holder_num")
        rc = await handle_shareholder_command_async(args, None)
        assert rc == 1


class TestDryRun:
    @pytest.mark.asyncio
    async def test_dry_run_prints_plan_without_provider(self, mock_shareholder_job):
        mock_shareholder_job.plan.return_value = [
            {
                "table": "share_holder",
                "sync_type": "shareholder_share_holder",
                "filter_column": "holder_enddate",
                "begin": 20130101,
                "end": 20261210,
                "first_sync": True,
                "codes": 1,
                "chunks": 1,
            }
        ]
        args = make_args(table="share_holder", dry_run=True)
        rc = await handle_shareholder_command_async(args, mock_shareholder_job)
        assert rc == 0
        mock_shareholder_job.plan.assert_awaited_once()
        mock_shareholder_job.run_daily.assert_not_awaited()
        mock_shareholder_job.run_backfill.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_dry_run_does_not_need_scheduler_guard(self, monkeypatch, mock_shareholder_job):
        monkeypatch.setattr(
            "galaxy_core.application.shareholder.command.scheduler_running_pid",
            lambda: 4321,
        )
        args = make_args(table="all", dry_run=True, allow_concurrent=False)
        rc = await handle_shareholder_command_async(args, mock_shareholder_job)
        assert rc == 0


class TestBackfillMode:
    @pytest.mark.asyncio
    async def test_backfill_uses_explicit_window(self, mock_shareholder_job):
        args = make_args(table="all", start="20130101", end="20241231")
        rc = await handle_shareholder_command_async(args, mock_shareholder_job)
        assert rc == 0
        mock_shareholder_job.run_backfill.assert_awaited_once()
        call_args, _call_kwargs = mock_shareholder_job.run_backfill.call_args
        tables, begin, end, symbols = call_args
        assert set(tables) == set(ShareholderTable)
        assert (begin, end) == (20130101, 20241231)
        assert symbols is None
        mock_shareholder_job.run_daily.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_backfill_end_defaults_to_today(self, mock_shareholder_job):
        args = make_args(table="holder_num", start="20240101")
        rc = await handle_shareholder_command_async(args, mock_shareholder_job)
        assert rc == 0
        _, begin, end, _symbols = mock_shareholder_job.run_backfill.call_args[0]
        assert begin == 20240101
        assert end == int(date.today().strftime("%Y%m%d"))

    @pytest.mark.asyncio
    async def test_backfill_partial_failure_returns_1(self, mock_shareholder_job):
        from galaxy_core.domain.value_objects import ShareholderSyncResult

        mock_shareholder_job.run_backfill.return_value = [
            ShareholderSyncResult(table=ShareholderTable.HOLDER_NUM, failed_chunks=[2])
        ]
        args = make_args(table="holder_num", start="20240101")
        rc = await handle_shareholder_command_async(args, mock_shareholder_job)
        assert rc == 1

    @pytest.mark.asyncio
    async def test_end_without_start_rejected(self, mock_shareholder_job):
        args = make_args(table="holder_num", end="20241231")
        rc = await handle_shareholder_command_async(args, mock_shareholder_job)
        assert rc == 1
        mock_shareholder_job.run_backfill.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_invalid_start_rejected(self, mock_shareholder_job):
        args = make_args(table="holder_num", start="2024-01-01")
        rc = await handle_shareholder_command_async(args, mock_shareholder_job)
        assert rc == 1

    @pytest.mark.asyncio
    async def test_end_before_start_rejected(self, mock_shareholder_job):
        args = make_args(table="holder_num", start="20241231", end="20240101")
        rc = await handle_shareholder_command_async(args, mock_shareholder_job)
        assert rc == 1


@pytest.mark.asyncio
async def test_backfill_universe_error_surfaces(mock_shareholder_job):
    """回填时 universe 为空(job raise)→ CLI 返回 1 而非静默成功."""
    mock_shareholder_job.run_backfill = AsyncMock(side_effect=RuntimeError("no universe"))
    args = make_args(table="holder_num", start="20240101")
    rc = await handle_shareholder_command_async(args, mock_shareholder_job)
    assert rc == 1
