"""股东/配股存储适配器 — 6 表 UPSERT(ShareholderStorePort 实现).

冲突键(实测,D-3..D-6):
- share_holder / holder_num / equity_structure / right_issue:自然键 UPSERT
- equity_pledge_freeze / equity_restricted:``row_hash``(业务元组 sha1)UPSERT —
  这两表自然键不唯一且允许 NULL,自然键唯一索引在 PG 下失效(NULL 互不相等)。

写入口径:
- 只写模型里存在的列(adapter 给整行 API 字段,多出来的 index 列在此丢弃)
- 批内按冲突键去重(保留最后一行),再按 [sync.batch].db_upsert 分批
- 冲突更新分支刷新 updated_at(INSERT 分支由 DB DEFAULT 填)
"""

import hashlib
import json
import logging
from datetime import date
from decimal import Decimal

from galaxy_core.database.core.async_connection import AsyncDatabaseManager
from galaxy_core.database.models.shareholder_data import (
    EquityPledgeFreeze,
    EquityRestricted,
    EquityStructure,
    HolderNum,
    RightIssue,
    ShareHolder,
)
from galaxy_core.domain.value_objects import ShareholderRecord, ShareholderTable
from galaxy_core.shared_kernel.exceptions import CacheError
from galaxy_core.shared_kernel.nocodb_schema import (
    NOCODB_SYSTEM_COLUMNS,
    coerce_nocodb_columns,
)
from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import SQLAlchemyError

logger = logging.getLogger(__name__)

_TABLE_MODEL_MAP: dict[ShareholderTable, type] = {
    ShareholderTable.SHARE_HOLDER: ShareHolder,
    ShareholderTable.HOLDER_NUM: HolderNum,
    ShareholderTable.EQUITY_STRUCTURE: EquityStructure,
    ShareholderTable.EQUITY_PLEDGE_FREEZE: EquityPledgeFreeze,
    ShareholderTable.EQUITY_RESTRICTED: EquityRestricted,
    ShareholderTable.RIGHT_ISSUE: RightIssue,
}

_CONFLICT_COLUMNS: dict[ShareholderTable, tuple[str, ...]] = {
    ShareholderTable.SHARE_HOLDER: ("symbol", "holder_enddate", "holder_name", "holder_type"),
    ShareholderTable.HOLDER_NUM: ("symbol", "holder_enddate"),
    ShareholderTable.EQUITY_STRUCTURE: ("symbol", "change_date"),
    ShareholderTable.EQUITY_PLEDGE_FREEZE: ("row_hash",),
    ShareholderTable.EQUITY_RESTRICTED: ("row_hash",),
    ShareholderTable.RIGHT_ISSUE: ("symbol", "rightsissue_year", "ann_date"),
}

# 需要 row_hash 代理冲突键的表(自然键不唯一/含 NULL)
_HASH_TABLES = frozenset(
    {
        ShareholderTable.EQUITY_PLEDGE_FREEZE,
        ShareholderTable.EQUITY_RESTRICTED,
    }
)

_HASH_EXCLUDED = frozenset({"row_hash", "id", "created_at", "updated_at"})


def compute_row_hash(row: dict) -> str:
    """业务元组 → 稳定 sha1(键排序 + 值归一,None 显式保留)."""

    def _norm(value: object) -> object:
        if isinstance(value, Decimal):
            return format(value.normalize(), "f")
        if isinstance(value, (date,)):
            return value.isoformat()
        return value

    payload = {k: _norm(v) for k, v in sorted(row.items()) if k not in _HASH_EXCLUDED}
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha1(encoded.encode("utf-8")).hexdigest()


class ShareholderStoreAdapter:
    """ShareholderStorePort 实现 — 6 表 UPSERT."""

    def __init__(self, db_manager: AsyncDatabaseManager) -> None:
        self._db = db_manager

    async def save(
        self,
        table: ShareholderTable,
        records: list[ShareholderRecord],
    ) -> int:
        """UPSERT 单表记录,返回实际写入行数(去重后)."""
        if not records:
            return 0

        model = _TABLE_MODEL_MAP.get(table)
        if model is None:
            raise ValueError(f"未知的股东/配股数据类型: {table}")

        conflict_cols = _CONFLICT_COLUMNS[table]
        model_columns = {col.name for col in model.__table__.columns}
        input_columns = model_columns - _HASH_EXCLUDED - NOCODB_SYSTEM_COLUMNS

        data_list: list[dict] = []
        skipped = 0
        for rec in records:
            row: dict = {k: v for k, v in rec.fields.items() if k in input_columns}
            row["symbol"] = rec.symbol
            # 自然键列不可空(自然键表);row_hash 表由 hash 承担唯一性
            if table not in _HASH_TABLES and any(row.get(col) is None for col in conflict_cols):
                skipped += 1
                continue
            data_list.append(row)

        if skipped:
            logger.warning(f"{table.value} 跳过 {skipped} 行(冲突键含空值)")

        data_list = coerce_nocodb_columns(model, data_list)
        if not data_list:
            return 0

        if table in _HASH_TABLES:
            for row in data_list:
                row["row_hash"] = compute_row_hash(row)

        # 批内按冲突键去重(保留最后出现)
        seen: dict[tuple, dict] = {}
        for row in data_list:
            seen[tuple(row.get(c) for c in conflict_cols)] = row
        data_list = list(seen.values())

        from galaxy_core.shared_kernel.utils.config_loader import get_config

        batch_size = get_config("sync.batch", "db_upsert", 100)
        if not isinstance(batch_size, int) or batch_size <= 0:
            batch_size = 100

        try:
            async with self._db.session() as session:
                for i in range(0, len(data_list), batch_size):
                    batch = data_list[i : i + batch_size]
                    stmt = pg_insert(model).values(batch)
                    update_dict = {
                        col.name: stmt.excluded[col.name]
                        for col in model.__table__.columns
                        if col.name not in conflict_cols
                        and col.name not in NOCODB_SYSTEM_COLUMNS
                        and col.name != "id"
                    }
                    update_dict["updated_at"] = func.now()
                    await session.execute(
                        stmt.on_conflict_do_update(
                            index_elements=list(conflict_cols),
                            set_=update_dict,
                        )
                    )
        except SQLAlchemyError as e:
            raise CacheError(
                message=f"保存股东/配股数据失败({table.value}): {e}",
                operation="save_shareholder_data",
                key=f"{table.value}:{len(records)}条",
            ) from e

        logger.debug(f"保存 {len(data_list)} 条 {table.value} 数据")
        return len(data_list)
