# galaxy-core

> A 股数据底座：从银河证券 **AmazingData** 采集行情，持久化至 **PostgreSQL/TimescaleDB**，
> 经 **provider**（OpenBB 标准）与 **api**（Finanalyzer 前端后端）两个消费面对外服务。

## 🏗️ 三顶层架构

```
            ┌─────────────── galaxy-core ───────────────┐
            │                                           │
AmazingData ──→ data/ ──→ PostgreSQL「galaxy」库 ←── provider/
 (SDK 采集)     (写链)      (TimescaleDB 存储)      (读链枢纽:OpenBB 标准)
                                                    │
                              ┌─────────────────────┼──────────────┐
                              ↓                     ↓              ↓
                          api/(HTTP :8001)    OpenBB SDK/AI     galaxy-tui
                       (Finanalyzer 前端后端)  (研究/Agent)     (终端,另仓)
```

**一个角色一层**：

| 顶层 | 角色 | 包名 | 说明 |
|---|---|---|---|
| `data/` | 写链：采集+存储 | `galaxy_core` | scheduler 定时链 + 盘中实时订阅 + CLI；DDD 分层（domain/services/adapters/database） |
| `provider/` | 读链枢纽：唯一数据转换层 | `openbb-provider-amazingdata` | galaxy 库 → OpenBB 标准 schema；**目标 = 单出口**（复权/字段/口径只此一份），api 与仓外消费者（galaxy-tui/OpenBB/AI）终态都经此取数 |
| `api/` | 消费者①：HTTP 服务 | `openbb-app` | fork [finanalyzer/api](https://github.com/finanalyzer/api)（MIT，上游跟踪、只做适配不重写）；FastAPI `:8001`，15 个 cn widgets + TradingView UDF，服务 [galaxy-web](../galaxy-web)（Finanalyzer 前端 fork） |

> 数据出口策略：**双出口为过渡常态**（api 暂 SQL 直读库），单出口为目标路线——
> provider 覆盖面做全后，api 数据源层逐步切 OpenBB Platform，全程保持 finanalyzer/api 上游跟踪。

## 📁 目录结构

```
galaxy-core/
├── data/                    # 采集+存储域(包 galaxy_core,src-layout)
│   └── src/galaxy_core/
│       ├── domain/          # 纯业务逻辑(值对象/端口/完整性)
│       ├── services/        # 应用服务层
│       ├── di/              # 依赖注入
│       ├── amazing_data/    # SDK client + provider adapters
│       ├── application/     # CLI + scheduler(含 realtime 订阅子进程)
│       ├── database/        # 连接/模型/存储适配/TimescaleDB
│       └── shared_kernel/   # 配置/工具/异常
├── provider/                # OpenBB provider(包 openbb-provider-amazingdata)
├── api/                     # finanalyzer/api fork(包 openbb-app,独立 py3.13 venv)
├── tests/                   # 测试(data 域为主;api/provider 自带 tests)
├── config/                  # settings.toml(+ dev)
├── alembic/                 # 迁移
├── scripts/                 # 运维脚本(realtime_sub.py / backfill 等)
├── wheels/                  # 银河私有 SDK(不入库,需自备)
└── docs/                    # 使用文档(见下)
```

## 🌌 galaxy-quant workspace 全景

| 仓 | 角色 |
|---|---|
| **galaxy-core**（本仓） | 数据底座：data + provider + api |
| galaxy-web | 前端：fork finanalyzer/app（OpenBB Workspace） |
| galaxy-tui | 终端：fork gloomberb，galaxy provider 插件（直连本库） |
| galaxy-backtest | 回测（独立） |

## ⚙️ 快速开始

> 从零部署的完整流程见 [docs/getting-started.md](docs/getting-started.md)。此处是速查版。

### 前置要求

- Python 3.14（data/provider）、3.13（api 自带 venv）、[uv](https://docs.astral.sh/uv/)
- PostgreSQL 15+ 与 TimescaleDB 2.x
- AmazingData SDK wheel（向银河证券申请，放入 `wheels/`）
- Infisical（自托管或官方云；凭证明细见 [docs/credentials.md](docs/credentials.md)）

### data 域（采集）

```bash
uv venv && source .venv/bin/activate
uv pip install wheels/*.whl          # AmazingData + tgw 私有 SDK(不入库,需向银河申请)
uv sync                              # 本包(editable)+ 依赖
cp .env.example .env                 # 填 INFISICAL_CLIENT_ID/SECRET/PROJECT_ID/SECRET_PATH
```

凭证管理：业务凭证（`GALAXY_*`/`DB_*`）以 [Infisical](https://infisical.com) 为准，
`get_env()` 按 `Infisical → .env → 默认值` 优先级读取。`.env` 只需填 MI 启动四项
（`INFISICAL_CLIENT_ID/SECRET/PROJECT_ID/SECRET_PATH`），业务凭证留空自动拉取；
DB 主机默认读 `DB_LOCAL_HOST`（本地回环），显式导出 `DB_HOST` 可覆盖（远程运维）。
无 Infisical 的公开部署环境才直填。**`.env` 不入 Git。**

```bash
galaxy-core init-db                  # 建表 + hypertable(危险:--recreate 会清库)
galaxy-core kline SH_A --interval day --start 20240101 --end 20241231
galaxy-core scheduler                # 自动同步(systemd 部署见 docs/scheduler.md)
```

7 个 CLI 命令全参数见 [docs/cli-reference.md](docs/cli-reference.md)。

### provider 域（OpenBB 标准读口）

```bash
uv pip install -e ".[openbb]"        # 根 extra,装 openbb-provider-amazingdata
python -c "from openbb import obb; print(obb.equity.price.historical('600000.SH', provider='amazingdata').to_df().tail())"
```

7 个 fetcher（行情/三表/quote/info/search）用法见 [docs/provider-api.md](docs/provider-api.md)。

### api 域（Finanalyzer 前端后端）

```bash
cd api && uv sync
cp openbb-app.env.example .env       # 填 APP_API_KEY + GALAXY_PG_*
uv run openbb-build                  # 必跑:provider 枚举重建
uv run uvicorn openbb_app.main:app --port 8001
curl -H "Authorization: Bearer $APP_API_KEY" 'localhost:8001/api/v1/cn/quote?ticker=600325'
```

15 个 cn widgets + TradingView UDF 端点表见 [docs/provider-api.md](docs/provider-api.md)。

## 🔁 同步节奏（生产，北京时间）

| 时刻 | 动作 |
|---|---|
| **00:10** | 全量链：非 K 线 → 日线/长周期 → 分钟定稿覆盖 → 残留追扫 → retention |
| **14:00-15:10** | realtime_sub 实时订阅窗口（ETF，min1/min5） |
| **11:50** + **00:05** | 会话刷新 timer（TGW 会话最长 24h）+ 午夜轮转兜底 |

universe/周期/窗口全在 `config/settings.toml` 可配。完整调度说明见 [docs/scheduler.md](docs/scheduler.md)。

## 📚 文档索引

| 文档 | 内容 |
|---|---|
| [docs/getting-started.md](docs/getting-started.md) | 从零到第一次同步：环境/凭证/建表/首跑/验证 |
| [docs/architecture.md](docs/architecture.md) | 数据流/DDD 分层/关键模式（DI/端口/分批/降级） |
| [docs/cli-reference.md](docs/cli-reference.md) | 7 命令全参数 + 常用示例 |
| [docs/credentials.md](docs/credentials.md) | Infisical/MI/DB 主机解析/无 Infisical 部署 |
| [docs/scheduler.md](docs/scheduler.md) | 调度链/systemd 部署/timer/运维红线 |
| [docs/provider-api.md](docs/provider-api.md) | provider 7 fetcher + api 15 widget + UDF |
| [docs/data-reference.md](docs/data-reference.md) | 35 表清单/字段口径/复权/时区语义 |
| [docs/naming-conventions.md](docs/naming-conventions.md) | 字段命名规范 |
| [docs/operations/](docs/operations/) | 运维备忘：service 单元/信号溯源/性能研究 |

## 📜 许可证

MIT © 2026 Laniakea Kamasylvia
