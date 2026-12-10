"""股东/配股数据提供者端口(6 表共用一条取数通道)."""

from typing import Protocol, runtime_checkable

from galaxy_core.domain.value_objects import ShareholderRecord, ShareholderTable


@runtime_checkable
class ShareholderProviderPort(Protocol):
    """ShareholderProviderPort — 对接 AmazingData 6 个股东/配股接口.

    单方法 + 枚举分发(6 接口签名与返回形状同族,逐方法复制只会产生分叉):
    - share_holder / holder_num / equity_structure / right_issue 返回 DataFrame
    - equity_pledge_freeze / equity_restricted 返回 dict[str, DataFrame]

    参数:
        table: 目标数据集(决定 SDK 方法与返回形状)
        symbols: 代码列表(如 ["600000.SH"]) — 调用方按 200/批切分
        begin_date: 过滤区间起始 YYYYMMDD int(过滤列见 ShareholderTableSpec)
        end_date: 过滤区间结束 YYYYMMDD int
    """

    async def fetch_table(
        self,
        table: ShareholderTable,
        symbols: list[str],
        begin_date: int,
        end_date: int,
    ) -> list[ShareholderRecord]: ...
