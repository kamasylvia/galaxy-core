"""nocodb 写入侧日期强转单测(低精度 YYYYMM/YYYY 补齐).

背景(2026-12-10 回填实测):``equity_pledge_freeze.begin_date`` 在 SDK 里出现
``'201601'``(月精度)与 ``'2008'``(年精度),旧的 8 位解析把它们原样透传给
asyncpg → ``'str' object has no attribute 'toordinal'``,整批 upsert 失败。
"""

from datetime import date, datetime

from galaxy_core.database.models.shareholder_data import EquityPledgeFreeze
from galaxy_core.shared_kernel.nocodb_schema import (
    _coerce_date_value,
    coerce_nocodb_columns,
)


class TestCoerceDateValue:
    def test_full_precision(self):
        assert _coerce_date_value("20240115") == date(2024, 1, 15)
        assert _coerce_date_value("2024-01-15") == date(2024, 1, 15)
        assert _coerce_date_value(20240115) == date(2024, 1, 15)

    def test_month_precision_pads_to_first_day(self):
        assert _coerce_date_value("201601") == date(2016, 1, 1)
        assert _coerce_date_value(201601) == date(2016, 1, 1)
        assert _coerce_date_value("2016-01") == date(2016, 1, 1)
        assert _coerce_date_value("201504") == date(2015, 4, 1)

    def test_year_precision_pads_to_jan_1(self):
        assert _coerce_date_value("2008") == date(2008, 1, 1)
        assert _coerce_date_value(2008) == date(2008, 1, 1)

    def test_invalid_month_returned_unchanged(self):
        """非法月份不猜:原样返回,让 DB 报错暴露(与旧行为一致)."""
        assert _coerce_date_value("201613") == "201613"

    def test_garbage_and_empty_returned_unchanged(self):
        assert _coerce_date_value("abc") == "abc"
        assert _coerce_date_value("") == ""
        assert _coerce_date_value(None) is None

    def test_datetime_and_date_passthrough(self):
        assert _coerce_date_value(datetime(2024, 1, 15, 12, 0, 0)) == date(2024, 1, 15)
        assert _coerce_date_value(date(2024, 1, 15)) == date(2024, 1, 15)


class TestCoerceOnPledgeModel:
    def test_mixed_precision_begin_date_all_become_dates(self):
        rows = [
            {"symbol": "600000.SH", "row_hash": "a", "begin_date": "200909"},
            {"symbol": "600000.SH", "row_hash": "b", "begin_date": "2008"},
            {"symbol": "600000.SH", "row_hash": "c", "begin_date": "20130702"},
            {"symbol": "600000.SH", "row_hash": "d", "begin_date": None},
        ]
        out = coerce_nocodb_columns(EquityPledgeFreeze, rows)
        assert [r["begin_date"] for r in out] == [
            date(2009, 9, 1),
            date(2008, 1, 1),
            date(2013, 7, 2),
            None,
        ]
