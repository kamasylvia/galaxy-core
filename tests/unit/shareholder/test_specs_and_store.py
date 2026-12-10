"""股东/配股表规格(D-1..D-9 固化)与 store 纯函数单元测试."""

import asyncio
from datetime import date
from unittest.mock import MagicMock

from galaxy_core.database.services.adapters.shareholder_store_adapter import (
    ShareholderStoreAdapter,
    compute_row_hash,
)
from galaxy_core.domain.value_objects import (
    SHAREHOLDER_TABLE_SPECS,
    ShareholderRecord,
    ShareholderTable,
)


class TestTableSpecs:
    def test_all_six_tables_present(self):
        assert set(SHAREHOLDER_TABLE_SPECS) == set(ShareholderTable)

    def test_sync_types_are_prefixed_and_unique(self):
        sync_types = [spec.sync_type for spec in SHAREHOLDER_TABLE_SPECS.values()]
        assert len(set(sync_types)) == 6
        assert all(s.startswith("shareholder_") for s in sync_types)
        # RetryPolicy 前缀匹配 [scheduler.shareholder]
        assert all(s.startswith("shareholder_") for s in sync_types)

    def test_sdk_methods(self):
        expected = {
            ShareholderTable.SHARE_HOLDER: "get_share_holder",
            ShareholderTable.HOLDER_NUM: "get_holder_num",
            ShareholderTable.EQUITY_STRUCTURE: "get_equity_structure",
            ShareholderTable.EQUITY_PLEDGE_FREEZE: "get_equity_pledge_freeze",
            ShareholderTable.EQUITY_RESTRICTED: "get_equity_restricted",
            ShareholderTable.RIGHT_ISSUE: "get_right_issue",
        }
        assert {t: s.sdk_method for t, s in SHAREHOLDER_TABLE_SPECS.items()} == expected

    def test_filter_columns_from_probe(self):
        """D-1 实测:报告期/变动日/公告日/上市日,不是统一公告日."""
        expected = {
            ShareholderTable.SHARE_HOLDER: "holder_enddate",
            ShareholderTable.HOLDER_NUM: "holder_enddate",
            ShareholderTable.EQUITY_STRUCTURE: "change_date",
            ShareholderTable.EQUITY_PLEDGE_FREEZE: "ann_date",
            ShareholderTable.EQUITY_RESTRICTED: "list_date",
            ShareholderTable.RIGHT_ISSUE: "ann_date",
        }
        assert {t: s.filter_column for t, s in SHAREHOLDER_TABLE_SPECS.items()} == expected

    def test_only_restricted_forwards(self):
        forwards = {t: s.forward_days for t, s in SHAREHOLDER_TABLE_SPECS.items() if s.forward_days}
        assert forwards == {ShareholderTable.EQUITY_RESTRICTED: 730}

    def test_report_period_tables_have_long_lookback(self):
        """报告期过滤的三表需覆盖年报披露滞后(≤120 天)→ 180 天回看."""
        for table in (
            ShareholderTable.SHARE_HOLDER,
            ShareholderTable.HOLDER_NUM,
            ShareholderTable.EQUITY_STRUCTURE,
        ):
            assert SHAREHOLDER_TABLE_SPECS[table].lookback_days == 180


class TestRowHash:
    def test_stable(self):
        row = {"symbol": "600000.SH", "ann_date": date(2024, 1, 1), "fro_shares": 1.0}
        assert compute_row_hash(row) == compute_row_hash(dict(row))

    def test_value_change_changes_hash(self):
        base = {"symbol": "600000.SH", "fro_shares": 1.0}
        changed = {"symbol": "600000.SH", "fro_shares": 2.0}
        assert compute_row_hash(base) != compute_row_hash(changed)

    def test_none_is_distinct_from_zero(self):
        assert compute_row_hash({"symbol": "x", "fro_shares": None}) != compute_row_hash(
            {"symbol": "x", "fro_shares": 0}
        )

    def test_system_columns_ignored(self):
        row = {"symbol": "x", "fro_shares": 1.0}
        noisy = dict(row, id=7, created_at="now", updated_at="now", row_hash="old")
        assert compute_row_hash(row) == compute_row_hash(noisy)


class TestSaveGuards:
    def test_empty_records_short_circuits(self):
        adapter = ShareholderStoreAdapter(MagicMock())
        assert asyncio.run(adapter.save(ShareholderTable.HOLDER_NUM, [])) == 0

    def test_rows_with_null_natural_key_skipped(self):
        """自然键表:冲突键含空值的行丢弃(不写 NULL 主键)."""
        adapter = ShareholderStoreAdapter(MagicMock())
        records = [
            ShareholderRecord(symbol="600000.SH", fields={"ann_date": "20240101"}),
            ShareholderRecord(
                symbol="600000.SH",
                fields={
                    "ann_date": "20240101",
                    "holder_enddate": "20231231",
                    "holder_name": "x",
                    "holder_type": None,
                },
            ),
        ]
        # holder_type 为空 → 两行都缺关键列 → 0 行(不触 DB)
        assert asyncio.run(adapter.save(ShareholderTable.SHARE_HOLDER, records)) == 0
