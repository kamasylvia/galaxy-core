"""add equity_pledge_freeze table — 股权质押/冻结(#24 W5).

冲突键 = ``row_hash``(D-4 实测自然键不唯一:同 (symbol,ann_date,holder,freeze_type,
begin_date) 出现 10 组重复;HOLDER_NAME/END_DATE/SHR_CATEGORY_CODE 可为 NULL,PG 下
自然键唯一索引对 NULL 失效)。故 id 代理主键 + row_hash 唯一键做 UPSERT 目标。

Revision ID: 37_add_pledge_freeze_table
Revises: 36_add_equity_structure_table
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy import inspect

from alembic import op

revision: str = "37_add_pledge_freeze_table"
down_revision: str | Sequence[str] | None = "36_add_equity_structure_table"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "equity_pledge_freeze"


def upgrade() -> None:
    if inspect(op.get_bind()).has_table(_TABLE):
        return
    op.create_table(
        _TABLE,
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("row_hash", sa.Text(), nullable=False, comment="业务元组 sha1"),
        sa.Column("symbol", sa.Text(), nullable=False, comment="MARKET_CODE"),
        sa.Column("ann_date", sa.Date(), nullable=True),
        sa.Column("holder_name", sa.Text(), nullable=True),
        sa.Column("holder_type_code", sa.Text(), nullable=True),
        sa.Column("fro_shares", sa.Numeric(), nullable=True, comment="质押/冻结股数(万股)"),
        sa.Column("begin_date", sa.Date(), nullable=True),
        sa.Column("end_date", sa.Date(), nullable=True),
        sa.Column("is_disfrozen", sa.Text(), nullable=True),
        sa.Column("frozen_institution", sa.Text(), nullable=True),
        sa.Column("freeze_type", sa.Text(), nullable=True, comment="1=质押 3=冻结(实测)"),
        sa.Column("total_holding_shr", sa.Numeric(), nullable=True),
        sa.Column("fro_shr_to_total_holding_ratio", sa.Numeric(), nullable=True),
        sa.Column("fro_shr_to_total_ratio", sa.Numeric(), nullable=True),
        sa.Column("total_pledge_shr", sa.Numeric(), nullable=True),
        sa.Column("total_holding_shr_ratio", sa.Numeric(), nullable=True),
        sa.Column("is_equity_pledge_repo", sa.Text(), nullable=True),
        sa.Column("disfrozen_time", sa.Date(), nullable=True),
        sa.Column("shr_category_code", sa.Text(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(), server_default=sa.text("now()"), nullable=True
        ),
        sa.Column(
            "updated_at", sa.DateTime(), server_default=sa.text("now()"), nullable=True
        ),
        sa.PrimaryKeyConstraint("id", name="equity_pledge_freeze_pkey"),
        sa.UniqueConstraint("row_hash", name="uq_equity_pledge_freeze_row_hash"),
    )
    op.create_index(
        "ix_equity_pledge_freeze_symbol_ann_date", _TABLE, ["symbol", "ann_date"]
    )
    op.create_index("ix_equity_pledge_freeze_ann_date", _TABLE, ["ann_date"])


def downgrade() -> None:
    op.drop_table(_TABLE)
