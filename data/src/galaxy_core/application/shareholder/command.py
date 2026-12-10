"""股东/配股数据命令处理模块(含「停 scheduler」代码护栏)."""

import argparse
import logging
import os
from datetime import date
from pathlib import Path
from typing import Any, Protocol

from galaxy_core.application.scheduler.jobs.shareholder_sync_job import (
    resolve_tables,
)

logger = logging.getLogger(__name__)

# 与 scheduler.py::AutoSyncScheduler._PID_FILE 同路径(相对项目根 cwd)
SCHEDULER_PID_FILE = Path("data/logs/scheduler.pid")


class _ShareholderJob(Protocol):
    """股东/配股 job 协议(ShareholderSyncJob 公开面)."""

    async def run_daily(self, today: date, target: str = "all", **kwargs: Any) -> None: ...

    async def run_daily_force(self, today: date, target: str = "all", **kwargs: Any) -> None: ...

    async def run_backfill(
        self,
        tables: list,
        begin: int,
        end: int,
        symbols: list[str] | None = None,
        *,
        stop_on_error: bool = False,
    ) -> list: ...

    async def plan(
        self,
        tables: list,
        today: date,
        symbols: list[str] | None = None,
        lookback_days: int | None = None,
    ) -> list[dict[str, Any]]: ...


def scheduler_running_pid() -> int | None:
    """调度器在跑则返回 PID,否则 None.

    判定与 scheduler.py::_is_our_process 同源:PID 存活 + ``/proc/<pid>/cmdline``
    含 ``galaxy_core`` 与 ``scheduler``(PID 被无关进程复用时视为未运行)。
    """
    try:
        pid = int(SCHEDULER_PID_FILE.read_text().strip())
    except ValueError, OSError:
        return None
    try:
        os.kill(pid, 0)
    except OSError:
        return None
    cmdline_path = Path(f"/proc/{pid}/cmdline")
    try:
        cmdline = cmdline_path.read_bytes().replace(b"\x00", b" ").decode(errors="replace")
    except OSError:
        # 非 Linux 或无权读:无法核实内容,保守视为在跑
        return pid
    if "galaxy_core" in cmdline and "scheduler" in cmdline:
        return pid
    return None


def _parse_yyyymmdd(value: str | None, label: str) -> int | None:
    """YYYYMMDD → int;None/空透传;非法抛 ValueError(调用者转返回码 1)."""
    if value in (None, ""):
        return None
    text = str(value).strip()
    if len(text) != 8 or not text.isdigit():
        raise ValueError(f"无效{label}（应为 YYYYMMDD）: {value!r}")
    try:
        date(int(text[:4]), int(text[4:6]), int(text[6:8]))
    except ValueError as e:
        raise ValueError(f"无效{label}（日期不存在）: {value!r}") from e
    return int(text)


async def handle_shareholder_command_async(
    args: argparse.Namespace,
    shareholder_job: _ShareholderJob | None = None,
) -> int:
    """处理 shareholder 命令.

    Returns:
        0 成功；1 失败(含被调度器护栏拒绝)；130 取消
    """
    try:
        table_target = getattr(args, "table", "all")
        try:
            tables = resolve_tables(table_target)
        except ValueError as e:
            logger.error(str(e))
            return 1
        try:
            start = _parse_yyyymmdd(getattr(args, "start", None), "起始日期")
            end = _parse_yyyymmdd(getattr(args, "end", None), "结束日期")
        except ValueError as e:
            logger.error(str(e))
            return 1
        if start is None and end is not None:
            logger.error("--end 只能与 --start 同用（回填模式需要显式区间）")
            return 1

        if shareholder_job is None:
            logger.error("shareholder_job 未注入")
            return 1

        symbol = getattr(args, "symbol", None)
        symbols = [symbol] if symbol else None
        lookback_days = getattr(args, "lookback_days", None)
        today = date.today()

        # --dry-run:只读水位,不发请求、不写状态(不需要停调度器)
        if getattr(args, "dry_run", False):
            plan = await shareholder_job.plan(
                tables, today, symbols=symbols, lookback_days=lookback_days
            )
            for row in plan:
                chunks = (
                    f"{row['chunks']} 批 (codes={row['codes']}, 请求 {row['chunks']} 次)"
                    if row["chunks"] is not None
                    else "批数待运行时解析(universe)"
                )
                logger.info(
                    f"[dry-run] {row['table']}: sync_type={row['sync_type']} "
                    f"过滤列={row['filter_column']} 区间={row['begin']}~{row['end']} "
                    f"水位→{row.get('watermark_end', '?')} "
                    f"首次采集={row['first_sync']} {chunks}"
                )
            logger.info("[dry-run] 未发请求、未写状态")
            return 0

        # 代码护栏:回填/增量都必须停调度器(shareholder-sync-plan §4.5 第 3 条)
        if not getattr(args, "allow_concurrent", False):
            pid = scheduler_running_pid()
            if pid is not None:
                logger.error(
                    f"检测到调度器在运行(PID {pid})。AM 单会话互踢,并发执行会让 "
                    f"scheduler 被 ForceLogout 静默退出。请先执行:\n"
                    f"  systemctl --user stop galaxy-core.service\n"
                    f"跑完再 systemctl --user start galaxy-core.service"
                    f"(确需并发可加 --allow-concurrent,自负互踢风险)"
                )
                return 1

        if start is not None:
            end_value = end if end is not None else int(today.strftime("%Y%m%d"))
            if end_value < start:
                logger.error(f"--end({end_value}) 早于 --start({start})")
                return 1
            logger.info(
                f"回填模式: tables={[t.value for t in tables]}, "
                f"{start}~{end_value}, symbols={symbols or 'universe'}"
            )
            results = await shareholder_job.run_backfill(tables, start, end_value, symbols)
            failed = [r for r in results if r.failed_chunks]
            for r in results:
                logger.info(
                    f"{r.table.value}: {r.begin}~{r.end} {r.chunks} 批 "
                    f"{r.records} 行 失败批={r.failed_chunks}"
                )
            if failed:
                logger.error(f"{len(failed)} 张表存在失败批次,见上方分表汇总")
                return 1
            logger.info("回填完成(未写 sync_state、未推水位)")
            return 0

        method = "run_daily_force" if getattr(args, "force", False) else "run_daily"
        logger.info(
            f"{method}(target={table_target!r}, symbols={symbols or 'universe'}, "
            f"lookback_days={lookback_days})"
        )
        await getattr(shareholder_job, method)(
            today,
            target=table_target,
            symbols=symbols,
            lookback_days=lookback_days,
        )
        logger.info("股东/配股数据同步命令执行完成")
        return 0
    except KeyboardInterrupt:
        logger.warning("操作被取消")
        return 130
    except Exception:  # noqa: BLE001 — CLI 边界:记录后转返回码
        logger.exception("命令执行失败")
        return 1
