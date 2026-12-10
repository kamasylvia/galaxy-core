# 自动同步（scheduler）

> 所有触发时刻按**北京时间**解释（`scheduler.py` 的 `_now_cst()`，与服务器系统时区无关）。

## 调度链（生产）

| 时刻（北京） | 动作 |
|---|---|
| **00:10** | 全量链：非 K 线（行业/基金流/财务/refdata/**股东配股 6 表**）→ 日线+长周期 T+1 → 分钟定稿覆盖（`is_final` 翻正）→ 残留追扫（往回 8 天）→ retention（分钟线 22 天滚动删） |
| **14:00-15:10** | realtime_sub 实时订阅窗口（ETF，min1/min5，`is_final=false` 实时行） |
| **11:50** / **00:05** | refresh timer：重启主服务换新 TGW 会话（SDK 长会话 3-4 天后 query 类接口静默返空，timer 保证会话 <24h）/ 午夜日志轮转断流兜底 |
| 12/20-12/31 的 00:00 | 交易日历同步下一年；平时 00:00 只做当前年完整性校验 |
| 失败重试 | kline 及各 job：`max_retries=3` + `retry_delay_minutes=60`（固定间隔） |

白天 TGW 会话独占给 realtime_sub：主进程 00:10 链登录的会话在 14:00 spawn 前主动
logout 释放，否则 realtime 登录触发 SDK ForceLogout 把主进程踢死（exit 0 静默死亡）。
股东/配股 6 表（#24）在该链的第 7 位（refdata 之后、K 线之前）：按 code 200/批严格串行，
水位 `last_sync_date(sync_type=shareholder_*, scope_key=NULL)` **只在全部批次成功后**推进；
单轮有**每晚封顶** `[shareholder].nightly_max_backfill_days`（默认 365 天）：数据终点 =
`min(today, 水位 + 窗口)`，水位只推到封顶后的实际完成日（不是 today），剩余缺口次日继续——
不封顶则长断档后一轮要拉 13 年，00:10 链必被拖死；
`[scheduler.shareholder]` 把重试收敛为 `max_retries=1` + `retry_delay_minutes=10`，
且 API 超时（`APITimeoutError`）不重试（滞留 SDK 线程会写同一数据集状态）。

分钟线双写语义：盘中 realtime 写 `is_final=false` 实时行 → 次日 00:10 用
`query_kline` 同窗覆盖为 `is_final=true` 定稿行 → 残留追扫处理 T+2 才发布的场景。

## 部署（systemd user service）

```bash
cp docs/operations/galaxy-core.service ~/.config/systemd/user/
# 按实际路径改 WorkingDirectory / EnvironmentFile / ExecStart
# 非 NixOS:删 Environment=LD_LIBRARY_PATH 行
systemctl --user daemon-reload
systemctl --user enable --now galaxy-core.service
sudo loginctl enable-linger <user>   # 开机自启(不登录也跑)
```

**必须同步部署 refresh timer**（见 [operations/](operations/)），否则 3-4 天后
日线/行业日行情/margin_detail 断档复发。部署后手动触发一次验证主服务重启生效。

```bash
systemctl --user status galaxy-core.service
journalctl --user -u galaxy-core.service -f
```

改 scheduler 代码后：`systemctl --user restart galaxy-core.service`。

## 日志排查

- 一进程一文件：`logs/{YYYYMMDD}/{HHMMSS}.log`，文件名与行内时间都是北京时间。
- 首行 logger 名分类：`tests.*`=测试污染（违规）、`__main__`=scheduler、
  `galaxy_core.database...`=CLI/同步任务、空文件=启动即崩。
- 生产只有 00:10/14:00 等整点触发；时间分散的日志基本是手动启动或测试。

## 运维红线（违反必丢数据）

1. **CLI 补数必须「停 scheduler → CLI → 启」**：并发登录 AM 会 TGW 互踢（废会话→杀进程都见过）。
2. **重建/长任务先 `stop`（`Restart=always` 下最好 `mask`）**，且补完立即 `start`——
   别覆盖 00:10/14:00 触发窗口。
3. universe 探测只用只读接口（见 architecture.md），禁 kline 单日同步探测。
4. `index_weight` 已暂停自动同步（AM 自 2026-05-14 停供，SDK 空响应有 bug），
   `disable_index_weight=true` 别动，等 SDK 修。
5. 分钟线只定稿 ETF（`minute_security_types=["EXTRA_ETF"]`）：全集分钟查询会击穿配额。

## 全量回填（空库首启，多天级）

1. `galaxy-core init-db` → `galaxy-core calendar --start-year 2013`
2. 停 scheduler（`stop` + 确认 `inactive`，必要时 `mask`）
3. 按依赖顺序 CLI 回填：refdata → K 线（`--auto`，不传 `--start` 让精度自适应）
   → 指数 → 资金流（per-symbol 三表用分批脚本，单只循环 5200 次 ≈ 5h）→ 财务
4. 清 `data/` 下断点续传状态文件（如 `backfill_industry_progress.txt`）
5. `start` 归还，观察次日 00:10 链

## 开发模式

`GALAXY_CONFIG_ENV=dev` 切 `config/settings.dev.toml`：30 分钟周期同步（`auto_sync_interval_minutes=30`），
K 线只跑 `day/week`，供本地联调。
