"""add right_issue table — 配股(#24 W7,30 列全量).

PK (symbol, rightsissue_year, ann_date):D-6 实测三键无重复、ANN_DATE 与
RIGHTSISSUE_CODE 均无空值;RIGHTSISSUE_YEAR 是 8 位日期串(如 '20221231'),按 Text 存。
D-1 实测 SDK 窗口过滤 ANN_DATE。

Revision ID: 39_add_right_issue_table
Revises: 38_add_equity_restricted_table
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy import inspect

from alembic import op

revision: str = "39_add_right_issue_table"
down_revision: str | Sequence[str] | None = "38_add_equity_restricted_table"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "right_issue"

# D-6 实测 9 个日期列
_DATE_COLUMNS = [
    "shareb_reg_date",
    "ex_dividend_date",
    "listed_date",
    "pay_start_date",
    "pay_end_date",
    "preplan_date",
    "smtg_ann_date",
    "pass_date",
    "approved_date",
    "execute_date",
    "result_date",
    "list_ann_date",
]

_NUMERIC_COLUMNS = [
    "price",
    "ratio",
    "ratio_molecular",
    "ratio_denominator",
    "amt_plan",
    "amt_real",
    "collection_fund",
    "expected_fund_raising",
]

_TEXT_COLUMNS = [
    "progress",
    "guarantor",
    "guartype",
    "rightsissue_code",
    "rightsissue_desc",
    "rightsissue_name",
    "subs_method",
]


def upgrade() -> None:
    if inspect(op.get_bind()).has_table(_TABLE):
        return
    op.create_table(
        _TABLE,
        sa.Column("symbol", sa.Text(), nullable=False, comment="MARKET_CODE"),
        sa.Column("rightsissue_year", sa.Text(), nullable=False, comment="配股年度(8 位日期串)"),
        sa.Column("ann_date", sa.Date(), nullable=False, comment="公告日"),
        *[sa.Column(c, sa.Date(), nullable=True) for c in _DATE_COLUMNS],
        *[sa.Column(c, sa.Numeric(), nullable=True) for c in _NUMERIC_COLUMNS],
        *[sa.Column(c, sa.Text(), nullable=True) for c in _TEXT_COLUMNS],
        sa.Column(
            "created_at", sa.DateTime(), server_default=sa.text("now()"), nullable=True
        ),
        sa.Column(
            "updated_at", sa.DateTime(), server_default=sa.text("now()"), nullable=True
        ),
        sa.PrimaryKeyConstraint(
            "symbol", "rightsissue_year", "ann_date", name="right_issue_pkey"
        ),
    )
    op.create_index("ix_right_issue_symbol_ann_date", _TABLE, ["symbol", "ann_date"])


def downgrade() -> None:
    op.drop_table(_TABLE)
