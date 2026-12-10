"""add holder_num table — 股东户数(#24 W3).

PK (symbol, holder_enddate):户数是每报告期一个数的曲线,修正公告覆盖旧值即正确
语义;ANN_DT(注意列名,非 ANN_DATE)作为属性列随 upsert 更新。

Revision ID: 35_add_holder_num_table
Revises: 34_add_share_holder_table
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy import inspect

from alembic import op

revision: str = "35_add_holder_num_table"
down_revision: str | Sequence[str] | None = "34_add_share_holder_table"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "holder_num"


def upgrade() -> None:
    if inspect(op.get_bind()).has_table(_TABLE):
        return
    op.create_table(
        _TABLE,
        sa.Column("symbol", sa.Text(), nullable=False, comment="MARKET_CODE"),
        sa.Column("holder_enddate", sa.Date(), nullable=False, comment="报告期末"),
        sa.Column("ann_dt", sa.Date(), nullable=True, comment="公告日 ANN_DT"),
        sa.Column("holder_num", sa.BigInteger(), nullable=True, comment="股东户数"),
        sa.Column("holder_total_num", sa.BigInteger(), nullable=True, comment="股东总户数"),
        sa.Column(
            "created_at", sa.DateTime(), server_default=sa.text("now()"), nullable=True
        ),
        sa.Column(
            "updated_at", sa.DateTime(), server_default=sa.text("now()"), nullable=True
        ),
        sa.PrimaryKeyConstraint("symbol", "holder_enddate", name="holder_num_pkey"),
    )
    op.create_index("ix_holder_num_symbol_ann_dt", _TABLE, ["symbol", "ann_dt"])


def downgrade() -> None:
    op.drop_table(_TABLE)
