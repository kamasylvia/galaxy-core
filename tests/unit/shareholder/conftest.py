"""股东/配股测试 fixtures."""

import argparse
from unittest.mock import AsyncMock, MagicMock

import pytest


def make_args(**overrides) -> argparse.Namespace:
    """构造 shareholder CLI 参数(默认 --allow-concurrent,避免命中调度器护栏)."""
    base = {
        "table": "all",
        "symbol": None,
        "start": None,
        "end": None,
        "lookback_days": None,
        "force": False,
        "dry_run": False,
        "allow_concurrent": True,
    }
    base.update(overrides)
    return argparse.Namespace(**base)


@pytest.fixture
def mock_shareholder_job() -> MagicMock:
    """ShareholderSyncJob 公开面 mock."""
    job = MagicMock()
    job.run_daily = AsyncMock()
    job.run_daily_force = AsyncMock()
    job.run_backfill = AsyncMock(return_value=[])
    job.plan = AsyncMock(return_value=[])
    return job
