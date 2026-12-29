# 服务边界

`app/profile_main.py` 中的 `create_app` 统一装配路由与读取器。容器、systemd 和 OpenAPI 导出都使用该入口。`app/main.py` 不创建第二个应用。

## 账号与资料

登录时验证密码，签名 Cookie 与数据库会话共同确定当前账号。前端角色标签只用于显示，业务读取不接受客户端代传其他账号。`app/api/profile.py` 处理 HTTP 约束；`app/profile/service.py` 在同一只读事务中合并档案和等级。数据库的嵌套账号与平面字段差异由 `app/infrastructure/postgres/profile_reader.py` 处理。

学习进度只读，使用 `app/profile/learning.py` 的选课读取器。等级条件根据本人路线发布快照和课程记录计算；申请与发证记录分别通过 `AccountApplicationReader` 和 `AccountCertificateReader` 读取。未启用申请写入或审批流程。

## 设置与会话

外观、通知和模型配置按账号保存。模型密钥只在服务器端使用，客户端获取脱敏摘要；加密密钥和 JWT 签名密钥独立管理。

`app/core/ai_context.py` 使用 `account_ai_context` 持久化对话。`PostgresChatStore` 为历史列表与详情提供读取路径，兼容 `chat_session`、`chat_message` 的历史数据。退出登录不等于删除对话，删除上下文也不等于清空其他历史数据源。

## 数据库

`docker/db/001_schema.sql` 是空演示库的初始化资产。`migrations/` 保留已有数据库的完整版本链，避免已部署修订失去前驱；其中旧业务表或函数不代表本服务仍提供相应 HTTP 接口。`docs/field-specs/` 为历史字段参考，当前响应以实际入口导出的 OpenAPI 为准。
