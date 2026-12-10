"""shareholder CLI parser 单元测试."""

import argparse

import pytest
from galaxy_core.application.shareholder.parser import create_shareholder_parser


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser()
    subparsers = parser.add_subparsers(dest="command")
    create_shareholder_parser(subparsers)
    return parser


def test_table_choices_include_all_and_six_tables():
    parser = _build_parser()
    args = parser.parse_args(["shareholder", "--table", "all"])
    assert args.table == "all"
    for alias in (
        "share_holder",
        "holder_num",
        "equity_structure",
        "pledge",
        "restricted",
        "right_issue",
    ):
        parsed = parser.parse_args(["shareholder", "--table", alias])
        assert parsed.table == alias


def test_invalid_table_rejected():
    parser = _build_parser()
    with pytest.raises(SystemExit):
        parser.parse_args(["shareholder", "--table", "not_a_table"])


def test_defaults():
    parser = _build_parser()
    args = parser.parse_args(["shareholder", "--table", "holder_num"])
    assert args.symbol is None
    assert args.start is None and args.end is None
    assert args.lookback_days is None
    assert args.force is False
    assert args.dry_run is False
    assert args.allow_concurrent is False


def test_flags_parsed():
    parser = _build_parser()
    args = parser.parse_args(
        [
            "shareholder",
            "--table",
            "restricted",
            "--symbol",
            "600000.SH",
            "--start",
            "20240101",
            "--end",
            "20241231",
            "--lookback-days",
            "90",
            "--force",
            "--dry-run",
            "--allow-concurrent",
        ]
    )
    assert args.symbol == "600000.SH"
    assert args.start == "20240101"
    assert args.end == "20241231"
    assert args.lookback_days == 90
    assert args.force and args.dry_run and args.allow_concurrent
