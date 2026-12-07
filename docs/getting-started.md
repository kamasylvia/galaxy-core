# 从零到第一次同步

> 10 分钟把 galaxy-core 跑起来：建环境 → 配凭证 → 建表 → 拉第一批数据 → 验证。

## 1. 前置要求

| 依赖 | 版本 | 说明 |
|---|---|---|
| Python | 3.14（data/provider）、3.13（api 独立 venv） | 经 [uv](https://docs.astral.sh/uv/) 管理 |
| PostgreSQL | 15+ | 需装 TimescaleDB 2.x 扩展 |
| AmazingData SDK | 私有 wheel | 向银河证券申请，放入 `wheels/`（不入库） |
| Infisical | 自托管/官方云均可 | 存 `GALAXY_*`/`DB_*` 业务凭证 |

建库（示例）：

```sql
CREATE DATABASE galaxy OWNER postgres;
\c galaxy
CREATE EXTENSION IF NOT EXISTS timescaledb;
```

## 2. 安装 data 域

```bash
git clone <repo> galaxy-core && cd galaxy-core
uv venv && source .venv/bin/activate
uv pip install wheels/*.whl    # AmazingData + tgw 私有 SDK
uv sync                        # galaxy_core(editable) + 依赖
cp .env.example .env
```

编辑 `.env`，填 **MI 启动四项**（其余留空，SDK 自动从 Infisical 拉）：

```bash
INFISICAL_CLIENT_ID=<Machine Identity client_id>
INFISICAL_CLIENT_SECRET=<secret>
INFISICAL_PROJECT_ID=<Finance 项目 workspaceId>
INFISICAL_SECRET_PATH=/Galaxy
```

Infisical 侧要求：Finance 项目 `/Galaxy` 路径下有 `GALAXY_USERNAME/PASSWORD/HOST/PORT`
+ `DB_LOCAL_HOST/DB_REMOTE_HOST/DB_PORT/DB_NAME/DB_USER/DB_PASSWORD`。
无 Infisical 的环境直接在 `.env` 填业务凭证（兜底逻辑见 [credentials.md](credentials.md)）。

## 3. 建表

```bash
galaxy-core init-db
# 运行 alembic upgrade head + 创建 hypertables
# --recreate 会删库重建，仅空库/重建场景用
```

验证头指向最新：`uv run alembic heads` 应只输出一行（单 head 约束）。

## 4. 拉第一批数据

先拉交易日历（K 线完整性检查依赖它），再拉一小批日线验证链路：

```bash
galaxy-core calendar --start-year 2013 --end-year 2026
galaxy-core kline 600000.SH --interval day --start 20240101 --end 20240131
galaxy-core kline EXTRA_ETF --interval day --start 20240101 --end 20240131
```

进度与结果都在日志里：`logs/{YYYYMMDD}/{HHMMSS}.log`（北京时间，一进程一文件）。

> ⚠️ universe 探测**禁止**用 kline 同步命令（会推进 `last_sync_date`、
> 跳过历史回填）。只读接口见 [architecture.md](architecture.md#universe-只读探测)。

## 5. 验证入库

```bash
uv run alembic current   # 走 resolve_db_host 连库,输出当前 head 即连通
```

或 SQL 直查：

```sql
SELECT symbol, count(*) FROM kline_day
WHERE trade_time >= '2024-01-01' GROUP BY 1 ORDER BY 1 LIMIT 5;
```

## 6. 启动自动同步

```bash
galaxy-core scheduler    # 前台跑,Ctrl-C 停
```

生产用 systemd user service 守护 + 每日会话刷新 timer，见 [scheduler.md](scheduler.md)。
首次全量回填（13 年历史）是多天级任务，流程见 scheduler.md「全量回填」节——
**重建/长任务期间必须先停 scheduler**（SDK 单例不并发，并发登录会互踢丢数据）。

## 7. 接消费面（可选）

- **研究/Agent**：装 provider extra，用 OpenBB 标准接口读库（见 [provider-api.md](provider-api.md)）
- **前端**：起 api 域（`:8001`），对接 galaxy-web（见 [provider-api.md](provider-api.md)）

## 故障速查

| 现象 | 先查 |
|---|---|
| `libstdc++.so.6` 缺失 | NixOS 需 `LD_LIBRARY_PATH=/run/current-system/sw/share/nix-ld/lib` |
| Infisical 拉不到值 | `.env` MI 四项 + `INFISICAL_PROJECT_ID` 是否 Finance 项目 ID（不是 identityId） |
| SDK 登录失败 | 是否有别的进程（scheduler/CLI）在并发登录——先停后跑 |
| `alembic heads` 多行 | 多 head，线性化到单 head 再 migrate |

下一步：[architecture.md](architecture.md) 理解数据流，或 [cli-reference.md](cli-reference.md) 查命令。
