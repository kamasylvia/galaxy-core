"""add equity_structure table — 股本结构(#24 W4,54 列全量,D-8).

PK (symbol, change_date):D-3 实测 (symbol, change_date) 无重复;D-1 实测 SDK 窗口
过滤 CHANGE_DATE。CURRENT_SIGN/IS_VALID 为文本码列(实测样本恒 0/1)。

Revision ID: 36_add_equity_structure_table
Revises: 35_add_holder_num_table
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy import inspect

from alembic import op

revision: str = "36_add_equity_structure_table"
down_revision: str | Sequence[str] | None = "35_add_holder_num_table"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "equity_structure"

# D-8 实测完整 46 个数值列(API 大写 → lower)
_NUMERIC_COLUMNS = [
    "tot_share",
    "float_share",
    "float_a_share",
    "float_b_share",
    "float_hk_share",
    "float_os_share",
    "tot_tradable_share",
    "rtd_a_share_inst",
    "rtd_a_share_domesnp",
    "rtd_share_senior",
    "rtd_a_share_foreign",
    "rtd_a_share_forjur",
    "rtd_a_share_fornp",
    "restricted_b_share",
    "other_rtd_share",
    "non_tradable_share",
    "ntrd_share_state_pct",
    "ntrd_share_state",
    "ntrd_share_statejur",
    "ntrd_share_domesjur",
    "ntrd_share_domes_initiator",
    "ntrd_share_ipojuris",
    "ntrd_share_genjuris",
    "ntrd_share_stra_investor",
    "ntrd_share_fund",
    "ntrd_share_nat",
    "tran_share",
    "float_share_senior",
    "share_inemp",
    "preferred_share",
    "ntrd_share_nlist_frgn",
    "staq_share",
    "net_share",
    "tot_a_share",
    "tot_b_share",
    "otca_share",
    "otcb_share",
    "tot_otc_share",
    "share_hk",
    "pre_non_tradable_share",
    "restricted_a_share",
    "rtd_a_share_state",
    "rtd_a_share_statejur",
    "rtd_a_share_other_domes",
    "rtd_a_share_other_domesjur",
    "tot_restricted_share",
]


def upgrade() -> None:
    if inspect(op.get_bind()).has_table(_TABLE):
        return
    op.create_table(
        _TABLE,
        sa.Column("symbol", sa.Text(), nullable=False, comment="MARKET_CODE"),
        sa.Column("change_date", sa.Date(), nullable=False, comment="变动生效日"),
        sa.Column("ann_date", sa.Date(), nullable=True, comment="公告日"),
        sa.Column("ex_change_date", sa.Date(), nullable=True, comment="除权变动日"),
        sa.Column("share_change_reason_str", sa.Text(), nullable=True),
        sa.Column("share_change_reason", sa.Text(), nullable=True),
        sa.Column("current_sign", sa.Text(), nullable=True, comment="当前有效标记"),
        sa.Column("is_valid", sa.Text(), nullable=True),
        *[sa.Column(c, sa.Numeric(), nullable=True) for c in _NUMERIC_COLUMNS],
        sa.Column(
            "created_at", sa.DateTime(), server_default=sa.text("now()"), nullable=True
        ),
        sa.Column(
            "updated_at", sa.DateTime(), server_default=sa.text("now()"), nullable=True
        ),
        sa.PrimaryKeyConstraint("symbol", "change_date", name="equity_structure_pkey"),
    )
    op.create_index(
        "ix_equity_structure_symbol_ann_date", _TABLE, ["symbol", "ann_date"]
    )
    op.create_index("ix_equity_structure_change_date", _TABLE, ["change_date"])


def downgrade() -> None:
    op.drop_table(_TABLE)
