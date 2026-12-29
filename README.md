# 卓工协会综合服务平台 API

本分支以 `app.profile_main:app` 为唯一的 FastAPI 应用。`app.main:app` 只重新导出同一个实例，旧启动命令不会再加载另一组业务路由。配套项目为 [服务平台前端](https://github.com/lizhaochao034-sudo/szumiee-service-web)。

## 接口范围

- `/health` 检查进程存活。`/api/auth/` 下的 `login`、`me`、`logout` 管理登录会话。
- `/api/v1/me/` 下提供个人资料、只读学习进度、成就、徽章、等级条件、申请记录和已发证书。
- 账号设置包括外观、通知、协会资料、模型配置与连接检查。模型密钥由服务端加密保存。
- AI 对话支持新建、续聊、历史列表与详情、读取最近上下文、删除单次或全部上下文。

这里不再提供原教学后端的作业、进度写入、助教或部长工作台、待办等接口。等级申请只有读取器，未装配写入存储，提交申请会返回 503。不要把本分支当作上游教学业务的完整替代品。

## 本地启动

建议用 Docker Compose 在本机创建独立演示库。在仓库根目录，将 `.env.docker.example` 复制为 `.env`（已有配置不要覆盖）。替换其中的数据库密码、演示密码、JWT 签名密钥和 Fernet 加密密钥，详见 [部署说明](DEPLOY.md)。然后执行：

```sh
docker compose up -d --build
```

默认 API 是 `http://127.0.0.1:8010`，PostgreSQL 是 `127.0.0.1:55435`。首次使用空数据卷时，数据库容器加载 `docker/db/001_schema.sql`。`seed` 只用于本地演示，会写入或更新合成账号，首个账号由 `DEMO_USERNAME` 指定。不得指向共享库。

前端设置 `SERVICE_API_URL=http://127.0.0.1:8010`、`NEXT_BASE_PATH=/servicesys`，本地页面来源为 `http://127.0.0.1:3301`。更换来源或子路径时，同步调整 `AUTH_ORIGINS` 和 `COOKIE_PATH`。

## 接口资产

```sh
python -B -m scripts.export_openapi
```

在项目的 Python 3.14 环境中运行。脚本从同一应用导出 [OpenAPI](docs/learning.openapi.json)，不需要数据库连接。前端还包含上游教学功能，不能用这个范围较小的快照直接覆盖前端完整 SDK。

参见 [设计说明](DESIGN.md)、[个人资料字段映射](docs/profile-field-mapping.md) 和 [部署说明](DEPLOY.md)。
