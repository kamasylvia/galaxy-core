"""股东/配股数据命令参数解析模块."""

from typing import Any

from galaxy_core.application.scheduler.jobs.shareholder_sync_job import TABLE_CHOICES


def create_shareholder_parser(subparsers: Any) -> Any:
    """创建 shareholder subparser.

    Args:
        subparsers: argparse subparsers 对象
    Returns:
        配置好的 shareholder parser

    #24 / shareholder-sync-plan §4.6:
    - 不传 ``--start``:与夜间调度同参数(读水位),写 sync_state 并推进水位
    - 传 ``--start``(回填模式):显式区间,**不写 sync_state、不推水位**
    - ``--dry-run``:只打印分批计划,不发请求
    """
    parser = subparsers.add_parser(
        "shareholder",
        help="同步股东/配股数据（AmazingData 6 表）",
        description=(
            "手动触发股东/配股数据同步（十大股东/股东户数/股本结构/质押冻结/"
            "限售解禁/配股）。默认尊重 SyncStateManager 日门控，--force 强制重跑。"
            "回填模式（--start）不写 sync_state、不推进水位。"
        ),
    )
    parser.add_argument(
        "--table",
        required=True,
        choices=list(TABLE_CHOICES),
        help=(
            "同步目标：\n"
            "- share_holder: 十大股东\n"
            "- holder_num: 股东户数\n"
            "- equity_structure: 股本结构\n"
            "- pledge: 股权质押/冻结\n"
            "- restricted: 限售解禁\n"
            "- right_issue: 配股\n"
            "- all: 6 表全量"
        ),
    )
    parser.add_argument(
        "--symbol",
        default=None,
        help="单票验证/排障（如 600000.SH）；省略则用全市场 universe",
    )
    parser.add_argument(
        "--start",
        default=None,
        help="回填模式起始 YYYYMMDD（显式区间 → 不写 sync_state、不推水位）",
    )
    parser.add_argument(
        "--end",
        default=None,
        help="回填模式结束 YYYYMMDD（仅与 --start 同用；省略取今天）",
    )
    parser.add_argument(
        "--lookback-days",
        type=int,
        default=None,
        help="覆盖单表默认回看天数（不传则用 ShareholderTableSpec 的实测值）",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="强制重跑：绕过 is_synced 日门控（仍写状态标记）",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="只打印分批计划（区间/批数/请求次数），不发请求、不写状态",
    )
    parser.add_argument(
        "--allow-concurrent",
        action="store_true",
        help=(
            "允许在调度器运行时执行（默认拒绝：AM 单会话互踢，"
            "并发会让 scheduler 被 ForceLogout 静默 exit 0）"
        ),
    )
    return parser
