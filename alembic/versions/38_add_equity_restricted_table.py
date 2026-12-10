"""add equity_restricted table — 限售解禁(#24 W6).

冲突键 = ``row_hash``(D-5 实测同 (symbol,list_date,type) 最多 112 行、SHARE_LST 有
NULL);唯一时间轴 list_date 可为未来日(查询前瞻 730 天写入)。

Revision ID: 38_add_equity_restricted_table
Revises: 37_add_pledge_freeze_table
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy import inspect

from alembic import op

revision: str = "38_add_equity_restricted_table"
down_revision: str | Sequence[str] | None = "37_add_pledge_freeze_table"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "equity_restricted"


def upgrade() -> None:
    if inspect(op.get_bind()).has_table(_TABLE):
        return
    op.create_table(
        _TABLE,
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("row_hash", sa.Text(), nullable=False, comment="业务元组 sha1"),
        sa.Column("symbol", sa.Text(), nullable=False, comment="MARKET_CODE"),
        sa.Column("list_date", sa.Date(), nullable=True, comment="解禁上市日"),
        sa.Column("share_lst_type_name", sa.Text(), nullable=True, comment="股份类型名"),
        sa.Column("share_ratio", sa.Numeric(), nullable=True),
        sa.Column("share_lst", sa.Numeric(), nullable=True, comment="解禁数量"),
        sa.Column("share_lst_is_ann", sa.Text(), nullable=True, comment="是否已公告"),
        sa.Column("close_price", sa.Numeric(), nullable=True),
        sa.Column("share_lst_market_value", sa.Numeric(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(), server_default=sa.text("now()"), nullable=True
        ),
        sa.Column(
            "updated_at", sa.DateTime(), server_default=sa.text("now()"), nullable=True
        ),
        sa.PrimaryKeyConstraint("id", name="equity_restricted_pkey"),
        sa.UniqueConstraint("row_hash", name="uq_equity_restricted_row_hash"),
    )
    op.create_index("ix_equity_restricted_list_date", _TABLE, ["list_date"])
    op.create_index(
        "ix_equity_restricted_symbol_list_date", _TABLE, ["symbol", "list_date"]
    )


def downgrade() -> None:
    op.drop_table(_TABLE)
