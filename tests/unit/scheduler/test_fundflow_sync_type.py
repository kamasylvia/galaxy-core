"""#23 回归:fundflow 的 sync_with_retry 调用点必须显式传 sync_type.

未传时 ``RetryPolicy.from_config(None)`` 只吃全局默认,``[scheduler.<prefix>]``
子表(如给事件表设的 max_retries=1)静默失效。
"""

from datetime import date
from unittest.mock import AsyncMock, MagicMock

import pytest
from galaxy_core.application.scheduler.jobs import fundflow_sync_job as ffmod
from galaxy_core.application.scheduler.jobs.fundflow_sync_job import (
    FundFlowSyncJob,
)

TODAY = date(2026, 12, 10)


def _job() -> FundFlowSyncJob:
    state = MagicMock()
    state.is_synced = AsyncMock(return_value=False)
    state.mark_running = AsyncMock()
    state.mark_success = AsyncMock()
    state.mark_failed = AsyncMock()
    provider = MagicMock()
    store = MagicMock()
    last_sync = MagicMock()
    last_sync.get_last_sync_date = AsyncMock(return_value=None)
    return FundFlowSyncJob(
        state_manager=state,
        akshare_provider=provider,
        amazing_provider=provider,
        akshare_store=store,
        amazing_store=store,
        last_sync_store=last_sync,
    )


@pytest.mark.parametrize(
    "target,expected_sync_types",
    [
        ("sector", ["akshare_sector_fund_flow"]),
        ("longhu", ["long_hu_bang"]),
        ("block", ["block_trading"]),
        ("margin", ["margin_summary", "margin_detail"]),
    ],
)
@pytest.mark.asyncio
async def test_sync_type_forwarded(monkeypatch, target, expected_sync_types):
    captured: list[str | None] = []

    async def fake_retry(func, name, *args, **kwargs):  # noqa: ARG001
        captured.append(kwargs.get("sync_type"))
        return True

    monkeypatch.setattr(ffmod, "sync_with_retry", fake_retry)
    await _job().run_daily(TODAY, target=target)
    assert captured == expected_sync_types
