"""股东/配股数据存储端口(6 表共用一条落库通道)."""

from typing import Protocol, runtime_checkable

from galaxy_core.domain.value_objects import ShareholderRecord, ShareholderTable


@runtime_checkable
class ShareholderStorePort(Protocol):
    """ShareholderStorePort — 股东/配股 6 表 UPSERT.

    save():
        table: 目标表(决定 ORM 模型与冲突键)
        records: adapter 产出的记录
        returns: 实际送入 UPSERT 的行数(批内按冲突键去重后)
    """

    async def save(
        self,
        table: ShareholderTable,
        records: list[ShareholderRecord],
    ) -> int: ...
