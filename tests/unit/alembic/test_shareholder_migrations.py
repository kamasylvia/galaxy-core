"""#24 股东/配股 6 迁移静态校验(链线性/幂等守卫/单 head).

纯静态读 migration 源码,不触 DB、不调 alembic CLI(对齐 tests/unit/alembic 既有形态)。
单 head 防护:AGENTS.md 2006-06-16 的双 head 事故回归。
"""

import re
from pathlib import Path

import pytest

VERSIONS = Path(__file__).resolve().parents[3] / "alembic" / "versions"

CHAIN = [
    ("34_add_share_holder_table.py", "34_add_share_holder_table", "33_obb_view_amount"),
    ("35_add_holder_num_table.py", "35_add_holder_num_table", "34_add_share_holder_table"),
    (
        "36_add_equity_structure_table.py",
        "36_add_equity_structure_table",
        "35_add_holder_num_table",
    ),
    (
        "37_add_pledge_freeze_table.py",
        "37_add_pledge_freeze_table",
        "36_add_equity_structure_table",
    ),
    (
        "38_add_equity_restricted_table.py",
        "38_add_equity_restricted_table",
        "37_add_pledge_freeze_table",
    ),
    ("39_add_right_issue_table.py", "39_add_right_issue_table", "38_add_equity_restricted_table"),
]

_NEW_TABLES = (
    "share_holder",
    "holder_num",
    "equity_structure",
    "equity_pledge_freeze",
    "equity_restricted",
    "right_issue",
)


@pytest.mark.parametrize("filename,revision,down_revision", CHAIN)
def test_revision_and_down_revision(filename, revision, down_revision):
    src = (VERSIONS / filename).read_text(encoding="utf-8")
    assert f'revision: str = "{revision}"' in src
    assert f'"{down_revision}"' in src


@pytest.mark.parametrize("filename,revision,down_revision", CHAIN)
def test_table_creation_is_idempotent(filename, revision, down_revision):
    """has_table 幂等包裹(重复 init-db 不炸)."""
    src = (VERSIONS / filename).read_text(encoding="utf-8")
    assert "inspect(op.get_bind()).has_table" in src


@pytest.mark.parametrize("table", _NEW_TABLES)
def test_table_names_registered_in_table_names(table):
    """六表必须登记 TABLE_NAMES(canonical→实际表名单一事实源)."""
    from galaxy_core.shared_kernel.nocodb_schema import TABLE_NAMES

    assert TABLE_NAMES[table] == table


def _revision_ids() -> dict[str, set[str]]:
    """扫描全部 migration:revision → 它引用的 down_revision 集合.

    revision 允许带/不带类型注解(历史上两种写法并存)。
    """
    out: dict[str, set[str]] = {}
    for path in VERSIONS.glob("*.py"):
        src = path.read_text(encoding="utf-8")
        match = re.search(r"^revision\s*(?::\s*str)?\s*=\s*[\"']([^\"']+)", src, re.M)
        if not match:
            continue
        down_match = re.search(r"^down_revision[^=]*=\s*(.+)$", src, re.M)
        downs: set[str] = set()
        if down_match:
            downs = set(re.findall(r"[\"']([^\"']+)[\"']", down_match.group(1)))
        out[match.group(1)] = downs
    return out


def test_single_alembic_head():
    """全仓唯一 head 且为 39_add_right_issue_table(34→39 串成单链)."""
    revisions = _revision_ids()
    referenced = {d for downs in revisions.values() for d in downs}
    heads = set(revisions) - referenced
    assert heads == {"39_add_right_issue_table"}, f"heads={sorted(heads)}"
