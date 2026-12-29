# 部署说明

## 本地 Docker Compose

使用 `.env.docker.example` 的变量名配置本地 `.env`，不要提交真实配置。

| 变量 | 约束 |
| --- | --- |
| `POSTGRES_PASSWORD`、`DEMO_PASSWORD` | 使用不同的本地随机密码，仅限隔离演示库。 |
| `JWT_SECRET` | 至少 32 字节的随机签名密钥。 |
| `MODEL_API_ENCRYPTION_KEY` | 独立的 Fernet 密钥，可用 `cryptography.fernet.Fernet.generate_key()` 生成。妥善备份，直接替换会导致已保存的模型密钥不可读。 |
| `API_PORT`、`DB_PORT` | 本地默认 8010、55435，只绑定回环地址。 |
| `AUTH_ORIGINS`、`COOKIE_PATH` | 按浏览器实际来源及 API 子路径配置。本地默认前端端口 3301，Cookie 路径 `/servicesys/api`。 |

`docker compose up -d --build` 依次启动 `db`、一次性 `seed`、`api`。项目名为 `szumiee-profile`，数据使用命名卷。数据库启动脚本只在空卷执行；重建镜像不会升级已有数据库。不要为了升级删除卷。

## 使用已有 PostgreSQL

准备 Python 3.14，使用 `.env.example` 配置服务连接、签名和加密密钥。`AUTH_MODE=account`、`BUSINESS_SCHEMA=zg` 为默认值，修改时在进程启动前导出环境变量。数据库必须已经具备匹配的业务表和授权。

```sh
uv sync --locked
uv run --no-sync uvicorn app.profile_main:app --host 127.0.0.1 --port 8010
```

[systemd 示例](deploy/szumiee-profile-api.service) 使用 `/opt/szumiee-service-api`、非特权服务账号 `szumiee` 和服务器内部端口 8011。部署前按实际路径、账号和反向代理调整。使用 [生产环境模板](deploy/env.production.example)，限制 `.env` 的读取权限，HTTPS 下启用 `COOKIE_SECURE`。不要同时启动旧服务抢占端口。

## 数据库升级

保留 `0001` 到 `0015_account_ai_context` 的版本链。`0013` 增加个人设置，`0014` 增加路线、认定材料、项目与会话表，`0015` 增加账号 AI 上下文。演示库初始化 SQL 与 Alembic 历史链的前置结构不同，不能直接叠加执行。更新已有库前，先由数据库负责人核对基线、目标 schema、权限、备份和回滚方案。不要对共享库自动执行迁移或演示数据脚本。
