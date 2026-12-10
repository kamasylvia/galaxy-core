"""sync_with_retry 的 no_retry_exceptions 语义(#24 使用)."""

from unittest.mock import AsyncMock

import pytest
from galaxy_core.application.scheduler.retry_handler import sync_with_retry
from galaxy_core.shared_kernel.exceptions.api import APITimeoutError


@pytest.fixture(autouse=True)
def _patch_sleep(monkeypatch):
    monkeypatch.setattr(
        "galaxy_core.application.scheduler.retry_handler.asyncio.sleep", AsyncMock()
    )


@pytest.mark.asyncio
async def test_fatal_exception_not_retried():
    """命中 no_retry_exceptions → 不重试、不 sleep,直接 False."""
    func = AsyncMock(side_effect=APITimeoutError(endpoint="get_holder_num", timeout_duration=600))
    result = await sync_with_retry(
        func,
        "shareholder_holder_num 20261210",
        no_retry_exceptions=(APITimeoutError,),
    )
    assert result is False
    assert func.call_count == 1


@pytest.mark.asyncio
async def test_other_exception_still_retried():
    """未命中 no_retry_exceptions 的异常仍走重试."""
    func = AsyncMock(side_effect=RuntimeError("boom"))
    result = await sync_with_retry(
        func,
        "shareholder_holder_num 20261210",
        no_retry_exceptions=(APITimeoutError,),
    )
    assert result is False
    assert func.call_count == 4  # initial + 3 retries(全局默认)


@pytest.mark.asyncio
async def test_fatal_exception_on_retry_stops_immediately():
    func = AsyncMock(
        side_effect=[
            RuntimeError("first"),
            APITimeoutError(endpoint="x", timeout_duration=1),
        ]
    )
    result = await sync_with_retry(
        func,
        "x",
        no_retry_exceptions=(APITimeoutError,),
    )
    assert result is False
    assert func.call_count == 2
