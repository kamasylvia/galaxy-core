"""股东/配股 6 表 ORM 模型(2026-12-10 接入,#24 / shareholder-sync-plan §3).

列名 = API 大写列名 lower();代码列统一 ``symbol``(MARKET_CODE 归一,实测
形如 ``600000.SH``);金额/股数 ``Numeric``;日期 ``Date``;编码/文本 ``Text``
(写入侧由 ``coerce_nocodb_columns`` 把 int/float 强转 str)。

冲突键实测结论(D-3..D-6,20 只票 13 年窗口):
- share_holder: (symbol, holder_enddate, holder_name, holder_type) 唯一
- holder_num: (symbol, holder_enddate) 唯一
- equity_structure: (symbol, change_date) 唯一(CURRENT_SIGN 在样本内恒 0,
  但 (symbol, change_date) 无重复;ann_date 留作属性列,修正公告覆盖旧行)
- equity_pledge_freeze / equity_restricted: 自然键不唯一(实测 5 键组 10 个重复、
  (symbol,list_date,type) 组最多 112 行),且 HOLDER_NAME/END_DATE/SHARE_LST 可为
  NULL —— PG「NULL 互不相等」使自然键唯一索引失效。故两表用 ``id`` 代理主键 +
  ``row_hash``(业务元组 sha1,含 NULL 标记)唯一键做 UPSERT 冲突目标。
- right_issue: (symbol, rightsissue_year, ann_date) 唯一(ANN_DATE 实测无空值);
  ``rightsissue_year`` 是 8 位日期串(如 '20221231'),按 Text 存。
"""

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import BigInteger, Date, DateTime, Index, Integer, Numeric, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .kline import Base


class ShareHolder(Base):
    """表 "share_holder" — 十大股东(get_share_holder).

    ``qty_num`` = 名次(实测 1..10),``holder_type`` = 股东类型码(实测 20),
    ``holder_quantity`` = 持股数,``float_qty`` = 流通持股数。
    """

    __tablename__ = "share_holder"
    __table_args__ = (Index("ix_share_holder_symbol_ann_date", "symbol", "ann_date"),)

    symbol: Mapped[str] = mapped_column(Text, primary_key=True)
    holder_enddate: Mapped[date] = mapped_column(Date, primary_key=True)
    holder_name: Mapped[str] = mapped_column(Text, primary_key=True)
    holder_type: Mapped[str] = mapped_column(Text, primary_key=True)
    ann_date: Mapped[date | None] = mapped_column(Date)
    qty_num: Mapped[int | None] = mapped_column(Integer)
    holder_holder_category: Mapped[str | None] = mapped_column(Text)
    holder_quantity: Mapped[Decimal | None] = mapped_column(Numeric)
    holder_pct: Mapped[Decimal | None] = mapped_column(Numeric)
    holder_sharecategoryname: Mapped[str | None] = mapped_column(Text)
    float_qty: Mapped[Decimal | None] = mapped_column(Numeric)
    created_at: Mapped[datetime | None] = mapped_column(DateTime)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime)


class HolderNum(Base):
    """表 "holder_num" — 股东户数(get_holder_num). 公告日列名是 ANN_DT."""

    __tablename__ = "holder_num"
    __table_args__ = (Index("ix_holder_num_symbol_ann_dt", "symbol", "ann_dt"),)

    symbol: Mapped[str] = mapped_column(Text, primary_key=True)
    holder_enddate: Mapped[date] = mapped_column(Date, primary_key=True)
    ann_dt: Mapped[date | None] = mapped_column(Date)
    holder_num: Mapped[int | None] = mapped_column(BigInteger)
    holder_total_num: Mapped[int | None] = mapped_column(BigInteger)
    created_at: Mapped[datetime | None] = mapped_column(DateTime)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime)


class EquityStructure(Base):
    """表 "equity_structure" — 股本结构(get_equity_structure,54 列全量,D-8)."""

    __tablename__ = "equity_structure"
    __table_args__ = (
        Index("ix_equity_structure_symbol_ann_date", "symbol", "ann_date"),
        Index("ix_equity_structure_change_date", "change_date"),
    )

    symbol: Mapped[str] = mapped_column(Text, primary_key=True)
    change_date: Mapped[date] = mapped_column(Date, primary_key=True)
    ann_date: Mapped[date | None] = mapped_column(Date)
    ex_change_date: Mapped[date | None] = mapped_column(Date)
    share_change_reason_str: Mapped[str | None] = mapped_column(Text)
    share_change_reason: Mapped[str | None] = mapped_column(Text)
    current_sign: Mapped[str | None] = mapped_column(Text)
    is_valid: Mapped[str | None] = mapped_column(Text)
    tot_share: Mapped[Decimal | None] = mapped_column(Numeric)
    float_share: Mapped[Decimal | None] = mapped_column(Numeric)
    float_a_share: Mapped[Decimal | None] = mapped_column(Numeric)
    float_b_share: Mapped[Decimal | None] = mapped_column(Numeric)
    float_hk_share: Mapped[Decimal | None] = mapped_column(Numeric)
    float_os_share: Mapped[Decimal | None] = mapped_column(Numeric)
    tot_tradable_share: Mapped[Decimal | None] = mapped_column(Numeric)
    rtd_a_share_inst: Mapped[Decimal | None] = mapped_column(Numeric)
    rtd_a_share_domesnp: Mapped[Decimal | None] = mapped_column(Numeric)
    rtd_share_senior: Mapped[Decimal | None] = mapped_column(Numeric)
    rtd_a_share_foreign: Mapped[Decimal | None] = mapped_column(Numeric)
    rtd_a_share_forjur: Mapped[Decimal | None] = mapped_column(Numeric)
    rtd_a_share_fornp: Mapped[Decimal | None] = mapped_column(Numeric)
    restricted_b_share: Mapped[Decimal | None] = mapped_column(Numeric)
    other_rtd_share: Mapped[Decimal | None] = mapped_column(Numeric)
    non_tradable_share: Mapped[Decimal | None] = mapped_column(Numeric)
    ntrd_share_state_pct: Mapped[Decimal | None] = mapped_column(Numeric)
    ntrd_share_state: Mapped[Decimal | None] = mapped_column(Numeric)
    ntrd_share_statejur: Mapped[Decimal | None] = mapped_column(Numeric)
    ntrd_share_domesjur: Mapped[Decimal | None] = mapped_column(Numeric)
    ntrd_share_domes_initiator: Mapped[Decimal | None] = mapped_column(Numeric)
    ntrd_share_ipojuris: Mapped[Decimal | None] = mapped_column(Numeric)
    ntrd_share_genjuris: Mapped[Decimal | None] = mapped_column(Numeric)
    ntrd_share_stra_investor: Mapped[Decimal | None] = mapped_column(Numeric)
    ntrd_share_fund: Mapped[Decimal | None] = mapped_column(Numeric)
    ntrd_share_nat: Mapped[Decimal | None] = mapped_column(Numeric)
    tran_share: Mapped[Decimal | None] = mapped_column(Numeric)
    float_share_senior: Mapped[Decimal | None] = mapped_column(Numeric)
    share_inemp: Mapped[Decimal | None] = mapped_column(Numeric)
    preferred_share: Mapped[Decimal | None] = mapped_column(Numeric)
    ntrd_share_nlist_frgn: Mapped[Decimal | None] = mapped_column(Numeric)
    staq_share: Mapped[Decimal | None] = mapped_column(Numeric)
    net_share: Mapped[Decimal | None] = mapped_column(Numeric)
    tot_a_share: Mapped[Decimal | None] = mapped_column(Numeric)
    tot_b_share: Mapped[Decimal | None] = mapped_column(Numeric)
    otca_share: Mapped[Decimal | None] = mapped_column(Numeric)
    otcb_share: Mapped[Decimal | None] = mapped_column(Numeric)
    tot_otc_share: Mapped[Decimal | None] = mapped_column(Numeric)
    share_hk: Mapped[Decimal | None] = mapped_column(Numeric)
    pre_non_tradable_share: Mapped[Decimal | None] = mapped_column(Numeric)
    restricted_a_share: Mapped[Decimal | None] = mapped_column(Numeric)
    rtd_a_share_state: Mapped[Decimal | None] = mapped_column(Numeric)
    rtd_a_share_statejur: Mapped[Decimal | None] = mapped_column(Numeric)
    rtd_a_share_other_domes: Mapped[Decimal | None] = mapped_column(Numeric)
    rtd_a_share_other_domesjur: Mapped[Decimal | None] = mapped_column(Numeric)
    tot_restricted_share: Mapped[Decimal | None] = mapped_column(Numeric)
    created_at: Mapped[datetime | None] = mapped_column(DateTime)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime)


class EquityPledgeFreeze(Base):
    """表 "equity_pledge_freeze" — 股权质押/冻结(get_equity_pledge_freeze).

    SDK 返回 dict[str, DataFrame](按 code 分表),adapter 先归一再落库。
    冲突目标 = ``row_hash``(见模块 docstring:D-4 自然键不唯一且有 NULL)。
    """

    __tablename__ = "equity_pledge_freeze"
    __table_args__ = (
        UniqueConstraint("row_hash", name="uq_equity_pledge_freeze_row_hash"),
        Index("ix_equity_pledge_freeze_symbol_ann_date", "symbol", "ann_date"),
        Index("ix_equity_pledge_freeze_ann_date", "ann_date"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    row_hash: Mapped[str] = mapped_column(Text)
    symbol: Mapped[str] = mapped_column(Text)
    ann_date: Mapped[date | None] = mapped_column(Date)
    holder_name: Mapped[str | None] = mapped_column(Text)
    holder_type_code: Mapped[str | None] = mapped_column(Text)
    fro_shares: Mapped[Decimal | None] = mapped_column(Numeric)
    begin_date: Mapped[date | None] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)
    is_disfrozen: Mapped[str | None] = mapped_column(Text)
    frozen_institution: Mapped[str | None] = mapped_column(Text)
    freeze_type: Mapped[str | None] = mapped_column(Text)
    total_holding_shr: Mapped[Decimal | None] = mapped_column(Numeric)
    fro_shr_to_total_holding_ratio: Mapped[Decimal | None] = mapped_column(Numeric)
    fro_shr_to_total_ratio: Mapped[Decimal | None] = mapped_column(Numeric)
    total_pledge_shr: Mapped[Decimal | None] = mapped_column(Numeric)
    total_holding_shr_ratio: Mapped[Decimal | None] = mapped_column(Numeric)
    is_equity_pledge_repo: Mapped[str | None] = mapped_column(Text)
    disfrozen_time: Mapped[date | None] = mapped_column(Date)
    shr_category_code: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime | None] = mapped_column(DateTime)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime)


class EquityRestricted(Base):
    """表 "equity_restricted" — 限售解禁(get_equity_restricted).

    无公告日列,唯一时间轴 = ``list_date``(可为未来日,前瞻 730 天写入)。
    冲突目标 = ``row_hash``(D-5:同 (symbol,list_date,type) 实测最多 112 行)。
    """

    __tablename__ = "equity_restricted"
    __table_args__ = (
        UniqueConstraint("row_hash", name="uq_equity_restricted_row_hash"),
        Index("ix_equity_restricted_list_date", "list_date"),
        Index("ix_equity_restricted_symbol_list_date", "symbol", "list_date"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    row_hash: Mapped[str] = mapped_column(Text)
    symbol: Mapped[str] = mapped_column(Text)
    list_date: Mapped[date | None] = mapped_column(Date)
    share_lst_type_name: Mapped[str | None] = mapped_column(Text)
    share_ratio: Mapped[Decimal | None] = mapped_column(Numeric)
    share_lst: Mapped[Decimal | None] = mapped_column(Numeric)
    share_lst_is_ann: Mapped[str | None] = mapped_column(Text)
    close_price: Mapped[Decimal | None] = mapped_column(Numeric)
    share_lst_market_value: Mapped[Decimal | None] = mapped_column(Numeric)
    created_at: Mapped[datetime | None] = mapped_column(DateTime)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime)


class RightIssue(Base):
    """表 "right_issue" — 配股(get_right_issue,30 列全量)."""

    __tablename__ = "right_issue"
    __table_args__ = (Index("ix_right_issue_symbol_ann_date", "symbol", "ann_date"),)

    symbol: Mapped[str] = mapped_column(Text, primary_key=True)
    rightsissue_year: Mapped[str] = mapped_column(Text, primary_key=True)
    ann_date: Mapped[date] = mapped_column(Date, primary_key=True)
    progress: Mapped[str | None] = mapped_column(Text)
    price: Mapped[Decimal | None] = mapped_column(Numeric)
    ratio: Mapped[Decimal | None] = mapped_column(Numeric)
    ratio_molecular: Mapped[Decimal | None] = mapped_column(Numeric)
    ratio_denominator: Mapped[Decimal | None] = mapped_column(Numeric)
    amt_plan: Mapped[Decimal | None] = mapped_column(Numeric)
    amt_real: Mapped[Decimal | None] = mapped_column(Numeric)
    collection_fund: Mapped[Decimal | None] = mapped_column(Numeric)
    shareb_reg_date: Mapped[date | None] = mapped_column(Date)
    ex_dividend_date: Mapped[date | None] = mapped_column(Date)
    listed_date: Mapped[date | None] = mapped_column(Date)
    pay_start_date: Mapped[date | None] = mapped_column(Date)
    pay_end_date: Mapped[date | None] = mapped_column(Date)
    preplan_date: Mapped[date | None] = mapped_column(Date)
    smtg_ann_date: Mapped[date | None] = mapped_column(Date)
    pass_date: Mapped[date | None] = mapped_column(Date)
    approved_date: Mapped[date | None] = mapped_column(Date)
    execute_date: Mapped[date | None] = mapped_column(Date)
    result_date: Mapped[date | None] = mapped_column(Date)
    list_ann_date: Mapped[date | None] = mapped_column(Date)
    guarantor: Mapped[str | None] = mapped_column(Text)
    guartype: Mapped[str | None] = mapped_column(Text)
    rightsissue_code: Mapped[str | None] = mapped_column(Text)
    rightsissue_desc: Mapped[str | None] = mapped_column(Text)
    rightsissue_name: Mapped[str | None] = mapped_column(Text)
    subs_method: Mapped[str | None] = mapped_column(Text)
    expected_fund_raising: Mapped[Decimal | None] = mapped_column(Numeric)
    created_at: Mapped[datetime | None] = mapped_column(DateTime)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime)
