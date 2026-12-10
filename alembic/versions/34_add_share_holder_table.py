"""add share_holder table — 十大股东(#24 W2).

PK (symbol, holder_enddate, holder_name, holder_type):D-1 实测 SDK 窗口过滤
HOLDER_ENDDATE;同一报告期多次公告(修正)落到同一行(后公告覆盖)。

Revision ID: 34_add_share_holder_table
Revises: 33_obb_view_amount
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy import inspect

from alembic import op

revision: str = "34_add_share_holder_table"
down_revision: str | Sequence[str] | None = "33_obb_view_amount"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "share_holder"


def upgrade() -> None:
    if inspect(op.get_bind()).has_table(_TABLE):
        return
    op.create_table(
        _TABLE,
        sa.Column("symbol", sa.Text(), nullable=False, comment="MARKET_CODE,如 600000.SH"),
        sa.Column("holder_enddate", sa.Date(), nullable=False, comment="报告期末 HOLDER_ENDDATE"),
        sa.Column("holder_name", sa.Text(), nullable=False, comment="股东名称"),
        sa.Column("holder_type", sa.Text(), nullable=False, comment="股东类型码 HOLDER_TYPE"),
        sa.Column("ann_date", sa.Date(), nullable=True, comment="公告日"),
        sa.Column("qty_num", sa.Integer(), nullable=True, comment="名次(实测 1..10)"),
        sa.Column("holder_holder_category", sa.Text(), nullable=True),
        sa.Column("holder_quantity", sa.Numeric(), nullable=True, comment="持股数"),
        sa.Column("holder_pct", sa.Numeric(), nullable=True, comment="持股比例"),
        sa.Column("holder_sharecategoryname", sa.Text(), nullable=True),
        sa.Column("float_qty", sa.Numeric(), nullable=True, comment="流通持股数"),
        sa.Column(
            "created_at", sa.DateTime(), server_default=sa.text("now()"), nullable=True
        ),
        sa.Column(
            "updated_at", sa.DateTime(), server_default=sa.text("now()"), nullable=True
        ),
        sa.PrimaryKeyConstraint(
            "symbol", "holder_enddate", "holder_name", "holder_type", name="share_holder_pkey"
        ),
    )
    op.create_index(
        "ix_share_holder_symbol_ann_date", _TABLE, ["symbol", "ann_date"]
    )


def downgrade() -> None:
    op.drop_table(_TABLE)
