"""#22 回归:[amazing_data].api_timeout_seconds 必须在财务 adapter 全部方法生效.

原实现 6 个方法都是裸 ``asyncio.to_thread``,`api_timeout_seconds=600` 在该路径
永不触发(AM 卡死时无限等,拖住整条链)。
"""

import asyncio
import time
from unittest.mock import MagicMock

import pytest
from galaxy_core.amazing_data.api.adapters.financial_data_provider_adapter import (
    InfoDataProviderAdapter,
)
from galaxy_core.amazing_data.api.client import AmazingDataClient
from galaxy_core.shared_kernel.exceptions.api import APITimeoutError

# (adapter 方法名, client 方法名)
_METHODS = [
    ("get_balance_sheet", "get_balance_sheet"),
    ("get_cash_flow", "get_cash_flow"),
    ("get_income_statement", "get_income_statement"),
    ("get_profit_express", "get_profit_express"),
    ("get_profit_notice", "get_profit_notice"),
    ("get_dividend", "get_dividend"),
]


@pytest.fixture
def client() -> MagicMock:
    return MagicMock(spec=AmazingDataClient)


@pytest.mark.parametrize("adapter_method,client_method", _METHODS)
def test_timeout_maps_to_api_timeout(client, adapter_method, client_method):
    adapter = InfoDataProviderAdapter(client)
    adapter._api_timeout = 0.01

    def slow(**kwargs):  # noqa: ARG001 — 模拟 AM 端挂起的阻塞调用
        time.sleep(0.2)
        return {}

    setattr(client, client_method, slow)
    with pytest.raises(APITimeoutError):
        asyncio.run(getattr(adapter, adapter_method)(["600000.SH"], "20240101", "20241231"))


def test_timeout_from_config(client, monkeypatch):
    """超时上限来自 [amazing_data].api_timeout_seconds(不是硬编码)."""
    import sys

    mod = sys.modules["galaxy_core.amazing_data.api.adapters.financial_data_provider_adapter"]
    monkeypatch.setattr(mod, "get_section", lambda section: {"api_timeout_seconds": 42})
    adapter = InfoDataProviderAdapter(client)
    assert adapter._api_timeout == 42
