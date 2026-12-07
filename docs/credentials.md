# 凭证管理

## 优先级链

`get_env(key, default)` 读取顺序：**Infisical → `os.environ`（含 `.env`）→ 默认值**。
`.env`（项目根，**不入 Git**）只放 MI 启动四项，业务凭证全部走 Infisical：

```bash
INFISICAL_CLIENT_ID=<Machine Identity client_id>
INFISICAL_CLIENT_SECRET=<secret>
INFISICAL_PROJECT_ID=<Finance 项目 workspaceId>   # 注意:不是 Machine Identity 的 identityId!
INFISICAL_SECRET_PATH=/Galaxy
```

进程启动时 `InfisicalConfig.initialize()` 用 MI 凭证换 `access_token`，
再从 `PROJECT_ID` + `SECRET_PATH` + `INFISICAL_ENVIRONMENT`(默认 `dev`) 拉业务 secrets。
模板见 `.env.example`。

## Infisical 侧（Finance 项目 `/Galaxy` 路径）

| 键 | 说明 |
|---|---|
| `GALAXY_USERNAME/PASSWORD/HOST/PORT` | AmazingData API 登录 |
| `DB_LOCAL_HOST` | 本地库主机（回环，默认用这个） |
| `DB_REMOTE_HOST` | 远程库主机（仅人工运维登记，代码不直读） |
| `DB_PORT/DB_NAME/DB_USER/DB_PASSWORD` | 库连接其余四项 |

## DB 主机解析（`resolve_db_host()`）

```
显式 DB_HOST(os.environ) > DB_LOCAL_HOST(Infisical → os.environ) > localhost
```

- 本地跑：什么都不用做，默认 `DB_LOCAL_HOST`（回环）。
- 远程运维：`export DB_HOST=<DB_REMOTE_HOST 的值>` 显式覆盖，用完即删。
- 消费点只有两处：`AsyncDatabaseManager.initialize` 与 `alembic/env.py`
 （+ 3 个运维脚本 `backfill_industry_daily_v2`/`fix_trading_calendar_20241022`/`realtime_sub`）。

验证解析链（打真实 Infisical，只读）：

```bash
uv run python -c "
from dotenv import load_dotenv; load_dotenv(dotenv_path='.env')
from galaxy_core.shared_kernel.utils.infisical_config import InfisicalConfig, resolve_db_host
print(sorted(InfisicalConfig.get_secrets()))
print(resolve_db_host())
"
```

## 无 Infisical 部署（公开/离线环境）

`.env` 直填业务凭证即成兜底（`get_env` 第二级）：

```bash
GALAXY_USERNAME=... / GALAXY_PASSWORD=... / GALAXY_HOST=... / GALAXY_PORT=...
DB_LOCAL_HOST=localhost / DB_PORT=5432 / DB_NAME=galaxy / DB_USER=... / DB_PASSWORD=...
```

## 为什么是 MI + SDK（历史结论）

- CLI 注入路线（`infisical run --`）依赖用户登录态，refresh token ~30 天过期后
  systemd 进程静默死亡且无法自动重登——已回退。
- Machine Identity 的 refresh token 不过期，是长跑进程的唯一解药；
  MI 凭证必须落地某处文件（`.env`），这是必然伴随物。
- `INFISICAL_*` 前缀 secret CLI 不导出，所以 MI 凭证只能 out-of-band 手动填 `.env`，
  不能从仓库自取。

## api 域凭证（独立）

api 有自己的 `.env`（模板 `api/openbb-app.env.example`）：`APP_API_KEY` +
`GALAXY_PG_HOST/PORT/DB/USER/PASSWORD`（直连 galaxy 库，不过 Infisical）。
provider 域缺省读 `GALAXY_PG_*` 环境变量，或经 OpenBB credentials 传入。
