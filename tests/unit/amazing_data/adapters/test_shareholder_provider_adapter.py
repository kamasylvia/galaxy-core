"""ShareholderProviderAdapter 单元测试(返回形状归一/空值/超时/串行)."""

import asyncio
import time
from unittest.mock import MagicMock

import pandas as pd
import pytest
from galaxy_core.amazing_data.api.adapters.shareholder_provider_adapter import (
    ShareholderProviderAdapter,
)
from galaxy_core.amazing_data.api.client import AmazingDataClient
from galaxy_core.domain.value_objects import ShareholderTable
from galaxy_core.shared_kernel.exceptions.api import APITimeoutError


@pytest.fixture
def client() -> MagicMock:
    return MagicMock(spec=AmazingDataClient)


@pytest.fixture
def adapter(client) -> ShareholderProviderAdapter:
    return ShareholderProviderAdapter(client)


def _fetch(adapter, table, symbols=("600000.SH",), begin=20240101, end=20240630):
    return asyncio.run(adapter.fetch_table(table, list(symbols), begin, end))


def test_dataframe_return_becomes_records(adapter, client):
    client.get_share_holder.return_value = pd.DataFrame(
        {
            "MARKET_CODE": ["600000.SH"],
            "ANN_DATE": ["20240420"],
            "HOLDER_ENDDATE": ["20240331"],
            "HOLDER_TYPE": [20],
            "HOLDER_NAME": ["上海国际集团"],
            "HOLDER_PCT": [None],
        }
    )
    records = _fetch(adapter, ShareholderTable.SHARE_HOLDER)
    assert len(records) == 1
    assert records[0].symbol == "600000.SH"
    assert records[0].fields["holder_name"] == "上海国际集团"
    assert records[0].fields["holder_type"] == 20
    assert records[0].fields["holder_pct"] is None
    assert "market_code" not in records[0].fields


def test_dict_return_merges_all_codes(adapter, client):
    client.get_equity_pledge_freeze.return_value = {
        "600000.SH": pd.DataFrame(
            {"ANN_DATE": ["20240626"], "HOLDER_NAME": ["雅戈尔"], "FRO_SHARES": [1200.0]}
        ),
        "000001.SZ": pd.DataFrame(
            {"ANN_DATE": ["20240507"], "HOLDER_NAME": ["平安"], "FRO_SHARES": [float("nan")]}
        ),
        "000002.SZ": pd.DataFrame(),
    }
    records = _fetch(adapter, ShareholderTable.EQUITY_PLEDGE_FREEZE)
    assert [r.symbol for r in records] == ["600000.SH", "000001.SZ"]
    assert records[1].fields["fro_shares"] is None


def test_nan_at_sentinels_become_none(adapter, client):
    client.get_equity_restricted.return_value = {
        "600000.SH": pd.DataFrame(
            {
                "LIST_DATE": ["20200904"],
                "SHARE_LST_TYPE_NAME": ["定向增发机构配售股份"],
                "SHARE_LST_IS_ANN": [float("nan")],
            }
        )
    }
    records = _fetch(adapter, ShareholderTable.EQUITY_RESTRICTED)
    assert records[0].fields["share_lst_is_ann"] is None
    assert records[0].fields["share_lst_type_name"] == "定向增发机构配售股份"


def test_empty_returns_empty(adapter, client):
    client.get_holder_num.return_value = pd.DataFrame()
    assert _fetch(adapter, ShareholderTable.HOLDER_NUM) == []
    client.get_right_issue.return_value = {}
    assert _fetch(adapter, ShareholderTable.RIGHT_ISSUE) == []


def test_timeout_maps_to_api_timeout(client):
    adapter = ShareholderProviderAdapter(client)
    adapter._api_timeout = 0.01

    def slow(**kwargs):  # noqa: ARG001 — 模拟阻塞型 SDK 调用
        time.sleep(0.2)
        return pd.DataFrame()

    client.get_holder_num = slow
    with pytest.raises(APITimeoutError):
        _fetch(adapter, ShareholderTable.HOLDER_NUM)


def test_same_dataset_calls_are_serialized(adapter, client):
    """同一数据集并发调用必须串行(SDK 状态驻留在 _info_data.<dataset>)."""
    active = {"now": 0, "max": 0}

    def slow(**kwargs):
        active["now"] += 1
        active["max"] = max(active["max"], active["now"])
        time.sleep(0.05)
        active["now"] -= 1
        return pd.DataFrame()

    client.get_holder_num = slow

    async def _run():
        await asyncio.gather(
            adapter.fetch_table(ShareholderTable.HOLDER_NUM, ["600000.SH"], 1, 2),
            adapter.fetch_table(ShareholderTable.HOLDER_NUM, ["000001.SZ"], 1, 2),
        )

    asyncio.run(_run())
    assert active["max"] == 1
