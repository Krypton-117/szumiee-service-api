# 个人资料接口字段映射

本文件记录 `GET /api/v1/me/profile` 当前阶段的数据库到协议映射。它只描述读路径，
不修改数据库结构，也不把数据库嵌套结构暴露给前端。

## 1. 物理结构结论

资料读取器支持两种账号结构：

- 本地演示库的 `zg.account` 是平面字段结构（`name`、`school`、
  `major`、`grade`、`student_number`、`department`、`training_status`、`roles` 等）。
- 云端开发库采用 `account-v2` 的 PostgreSQL composite 结构：`account.personal`、
  `account."职务"`、`account.learning`、`account.achievements`、`account.settings`，
  并保留若干生成的兼容列。教室增量启用后还存在 `account.classroom` 和 `zg.classroom`。

资料读取适配器优先读嵌套结构；如果目标库没有 `personal` / `职务` 列，则在保存点内
回退到平面结构。路由、Pydantic 响应模型和前端契约不感知这两种物理差异。

## 2. 字段逐一对应

| API 字段 | 嵌套云库来源 | 本地平面库来源 | 当前处理 |
| --- | --- | --- | --- |
| `accountId` | `zg.account.account_id` | `zg.account.account_id` | 由会话账号标识提供，不接受前端传入 ID |
| `name` | `to_jsonb(personal)->>'name'` | `account.name` | 原样映射，缺失为 `null` |
| `school` | `personal.school` | `account.school` | 原样映射 |
| `major` | `personal.major` | `account.major` | 原样映射 |
| `grade` | `personal.grade` | `account.grade` | 原样映射 |
| `studentNumber` | `personal.student_number` | `account.student_number` | 原样映射 |
| `department` | 优先 `("职务").department`，回退 `personal.department` | `account.department` | 不从其他成员补齐 |
| `trainingStatus` | `personal.training_status` | `account.training_status` | 仅作展示文本 |
| `identity` | 当前 `("职务").active[].kind` | `account.roles` | 按现有菜单口径生成“学员 / 助教 / 部长”展示文本，不参与授权 |
| `engineerLevels` | `zg.certification` 的本人当前申请/认定记录 | 同左 | 沿用现有 `ApplicationReader`；明确无记录为 `[]`，记录不确定为 `null` |
| `affiliation` | 个人资料或职务的归属 | `account_profile_extension.affiliation` | 不根据用户名、培训状态或角色推断 |
| `associationStatus` | 个人资料或职务中的协会状态 | `account_profile_extension.association_status` | 缺失为 `null` |
| `campPeriods` | 个人资料或职务中的营期 | `account_profile_extension.camp_periods` | 区分未知和已确认为空 |
| `seatInfo` | `account.classroom`，按教室编号补充名称 | 扩展表的 `camp_year`、`classroom`、`seat_number` | 优先使用扩展表中的有效信息 |

## 3. 空值语义

- `affiliation: null`：没有可靠的归属信息。
- `campPeriods: []`：已确认无培训经历；`null` 表示没有可靠来源。
- `seatInfo: null`：没有分配座位，或数据库没有座位结构；不是数据库故障。
- `engineerLevels: []`：认定记录来源可用且确认没有已授予等级；`null` 表示读取来源不可用
  或记录结论不确定。

## 4. 工程边界

- `app/api/profile.py` 只负责会话、HTTP 状态码和查询参数约束。
- `app/profile/models.py` 保存稳定的 API/domain 模型。
- `app/profile/service.py` 在同一 `REPEATABLE READ, READ ONLY` 快照中组合资料与等级。
- `app/infrastructure/postgres/profile_reader.py` 是唯一处理 composite、JSONB 路径和平面兼容
  查询的 PostgreSQL 适配器。
- 后续数据库重构优先修改适配器；只要协议字段语义不变，不应改路由和前端。


## 5. 四个个人页面的扩展结构

个人页面统一由 `app/profile_main.py` 装配。没有业务记录时，接口返回空数组或空字段。

| 页面 | 前端读取接口 | 已有字段/表 | 新增空结构 | 空数据响应语义 |
| --- | --- | --- | --- | --- |
| 我的成就 | `GET /api/v1/me/achievements` | `badge`、`badge_award`、`admin_badge_award_meta` | `achievement_project`、`project_member` | `badges: []`、`projects: []` |
| 工程师等级 | `GET /api/v1/me/certification/eligibility`、`/certification/applications`、`/certificates`、`/learning-progress` | `certification`、`account_certifications`、课程/选课/进度表 | `learning_route_release`、`certification_application_material` | 固定返回初阶/中阶/高阶/卓越四级，课程和证书为空 |
| 设置 | `/appearance`、`/notification-preferences`、`/association-profile`、`/model-api-config` | `account`、`account_profile_extension`、`association_profile`、`account_model_api_config` | 无 | 未发布协会或未配置模型时返回 `configured: false` |
| 对话/历史聊天 | `/chat-sessions`、`/chat-sessions/{id}`、`/chat/context`、`/chat/completions` | `chat_session`、`chat_message` | `account_ai_context` | `total/matched/continuable: 0`，`items: []` |

其中 `project_member.account_id`、`chat_session.account_id`、认证材料的
`student_id` 都是服务端按当前会话绑定的账号键；个人查询不会接受前端传入的其他账号。

## 6. 数据库迁移与部署

- 增量迁移：`0013_profile_settings`、`0014_profile_pages`、`0015_account_ai_context`。
- 新数据库初始化：`docker/db/001_schema.sql` 已包含同样的幂等建表语句。
- 个人页面镜像入口：`uvicorn app.profile_main:app`。
- API 契约更新后，在 API 仓运行 `python -B -m scripts.export_openapi`。手动核对前端保留的上游教学契约，合并个人服务增量后再重新生成 SDK。
