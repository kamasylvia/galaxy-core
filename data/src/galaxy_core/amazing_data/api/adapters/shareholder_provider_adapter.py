"""股东/配股 provider adapter — 包装 AmazingData 6 个接口(shareholder 6 表).

约束(shareholder-sync-plan §4.4/§4.5):
- ``asyncio.to_thread`` 只在 adapter 层;每次调用包 ``asyncio.wait_for``
  ([amazing_data].api_timeout_seconds),超时映射 ``APITimeoutError``。
- SDK 非线程安全,同一数据集并发调用会互相覆盖 ``self._info_data.<dataset>``:
  按数据集加 ``asyncio.Lock`` 串行(链内本就串行,锁只在防 CLI 与 scheduler 撞车)。
- 返回形状两类:DataFrame(share_holder/holder_num/equity_structure/right_issue)
  与 dict[str, DataFrame](equity_pledge_freeze/equity_restricted),此处统一归一。
- 单批 code 数由调用方(job)切分,adapter 不再分批。
"""

import asyncio
import logging
from typing import Any

import pandas as pd
from galaxy_core.amazing_data.api.client import AmazingDataClient
from galaxy_core.domain.value_objects import (
    SHAREHOLDER_TABLE_SPECS,
    ShareholderRecord,
    ShareholderTable,
)
from galaxy_core.shared_kernel.exceptions.api import APITimeoutError
from galaxy_core.shared_kernel.utils.config_loader import get_section

logger = logging.getLogger(__name__)


def _clean_value(value: Any) -> Any:
    """NaN/NaT/空串 → None;numpy 标量 → python 标量."""
    if value is None:
        return None
    if isinstance(value, float) and pd.isna(value):
        return None
    if value is pd.NaT:
        return None
    if isinstance(value, str):
        return None if value.strip() in ("", "nan", "NaN", "None", "NaT") else value
    # numpy 标量(pandas 1.x 下 to_dict 可能给 np.int64/float64)
    if hasattr(value, "item") and not isinstance(value, (list, dict, tuple)):
        try:
            return value.item()
        except ValueError, AttributeError:
            return value
    return value


class ShareholderProviderAdapter:
    """ShareholderProviderPort 实现 — 6 个 InfoData 股东/配股接口."""

    def __init__(self, client: AmazingDataClient) -> None:
        self._client = client
        self._api_timeout = get_section("amazing_data").get("api_timeout_seconds", 600)
        # 数据集级串行锁(SDK 状态驻留在 self._info_data.<dataset>)
        self._locks: dict[ShareholderTable, asyncio.Lock] = {}

    def _get_local_path(self) -> str:
        """本地 HDF5 缓存绝对路径(SDK 要求;缺失时回落全量下载)."""
        from pathlib import Path

        raw_cache = get_section("amazing_data").get("local_path", "./data/local_cache/")
        local_path = str(Path(raw_cache).resolve())
        if raw_cache.endswith("/"):
            local_path += "/"
        return local_path

    async def fetch_table(
        self,
        table: ShareholderTable,
        symbols: list[str],
        begin_date: int,
        end_date: int,
    ) -> list[ShareholderRecord]:
        """拉取单表一批 code 的数据.

        Raises:
            APITimeoutError: SDK 调用超过 [amazing_data].api_timeout_seconds
        """
        spec = SHAREHOLDER_TABLE_SPECS[table]
        if not symbols:
            return []
        lock = self._locks.setdefault(table, asyncio.Lock())
        async with lock:
            method = getattr(self._client, spec.sdk_method)
            try:
                raw = await asyncio.wait_for(
                    asyncio.to_thread(
                        method,
                        code_list=symbols,
                        local_path=self._get_local_path(),
                        is_local=False,
                        begin_date=begin_date,
                        end_date=end_date,
                    ),
                    timeout=self._api_timeout,
                )
            except TimeoutError as e:
                raise APITimeoutError(
                    endpoint=spec.sdk_method, timeout_duration=self._api_timeout
                ) from e
        return self._to_records(table, raw)

    def _to_records(self, table: ShareholderTable, raw: Any) -> list[ShareholderRecord]:
        """SDK 返回 → ShareholderRecord 列表(DataFrame / dict 两种形状)."""
        frames = self._iter_frames(raw)
        records: list[ShareholderRecord] = []
        for code, frame in frames:
            if frame is None or frame.empty:
                continue
            df = frame if "MARKET_CODE" in frame.columns else frame.reset_index()
            for row in df.to_dict("records"):
                symbol = _clean_value(row.get("MARKET_CODE")) or code
                if not symbol:
                    logger.warning(f"{table.value} 跳过无 MARKET_CODE 的行(code={code})")
                    continue
                fields = {
                    col.lower(): _clean_value(val)
                    for col, val in row.items()
                    if col not in ("MARKET_CODE", "index")
                }
                records.append(ShareholderRecord(symbol=str(symbol), fields=fields))
        logger.debug(f"{table.value}: {len(frames)} 个 code → {len(records)} 行")
        return records

    @staticmethod
    def _iter_frames(raw: Any) -> list[tuple[str | None, pd.DataFrame | None]]:
        """归一返回形状 → [(code, DataFrame)].

        - DataFrame(share_holder/holder_num/equity_structure/right_issue)→ 单帧(code=None)
        - dict[str, DataFrame](pledge/restricted)→ 逐 code
        - dict[str, Series](少数接口横向格式)→ pd.DataFrame(data)
        """
        if isinstance(raw, pd.DataFrame):
            return [(None, raw)]
        if isinstance(raw, dict):
            if not raw:
                return []
            first = next(iter(raw.values()))
            if isinstance(first, pd.Series):
                try:
                    return [(None, pd.DataFrame(raw))]
                except ValueError, TypeError:
                    return []
            return [(str(code), df) for code, df in raw.items()]
        return []
