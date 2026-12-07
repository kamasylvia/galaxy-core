# 运维备忘

不常用但关键时刻救命的文档：

| 文件 | 内容 |
|---|---|
| [galaxy-core.service](galaxy-core.service) | systemd user service 单元模板（部署见 [../scheduler.md](../scheduler.md)） |
| [galaxy-core-refresh.service](galaxy-core-refresh.service) / [galaxy-core-refresh.timer](galaxy-core-refresh.timer) | 每日会话刷新 oneshot + timer（必须同步部署，见 scheduler.md） |
| [scheduler-signal-audit.md](scheduler-signal-audit.md) | 内核 auditd 信号溯源配置（抓"谁杀了 scheduler"，需 sudo） |
| [minute-kline-cache-research.md](minute-kline-cache-research.md) | 分钟线缓存方案调研（历史研究结论存档） |

日常操作走 [../scheduler.md](../scheduler.md)（部署/调度链/红线）。
