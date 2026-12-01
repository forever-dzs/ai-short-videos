# 墨影后端架构设计文档

> 适用项目：`moying-server`
>
> 文档目标：让第一次接触本项目的开发人员理解 API、Worker、Maintenance、Job、租约、锁、Arq、PostgreSQL、Redis、MinIO、Provider 轮询、SSE 和完整 AI 生产链路。
>
> 代码基线日期：2026-12-01

## 1. 项目定位

该项目是“墨影 AI 小说转短视频平台”的模块化单体后端。

“模块化单体”意味着：

- 代码在一个 Python 项目中。
- API、Worker、Maintenance 三个运行进程共享业务代码、配置和数据模型。
- 基础设施由 PostgreSQL、Redis、MinIO 和外部模型/媒体供应商组成。
- 当前没有拆成微服务，也没有使用 LangChain 或 LangGraph。

入口文件：

- API：[app/main.py](../app/main.py)
- Worker：[app/worker_main.py](../app/worker_main.py)
- Maintenance：[app/maintenance_main.py](../app/maintenance_main.py)
- 公共配置：[app/core/config.py](../app/core/config.py)
- 依赖清单：[pyproject.toml](../pyproject.toml)

## 2. 技术栈

| 领域 | 技术 | 用途 |
| --- | --- | --- |
| Web API | FastAPI | HTTP API、依赖注入、OpenAPI |
| ORM | SQLAlchemy 2 Async | 异步数据库访问 |
| 数据库驱动 | asyncpg | PostgreSQL 异步连接 |
| 数据库迁移 | Alembic | 版本化 schema |
| 数据校验 | Pydantic 2 | DTO、协议配置、AI 输出 Schema |
| 队列 | Arq | 基于 Redis 的 Python 异步任务队列 |
| Redis 客户端 | redis-py async | Arq 连接、SSE Pub/Sub |
| 对象存储 | MinIO SDK | 上传、下载、预签名 URL |
| HTTP 客户端 | httpcore / httpx | Provider 调用、安全 SSRF 防护 |
| 认证 | PyJWT + Argon2 | Access Token、密码哈希 |
| 加密 | cryptography/Fernet | 模型 API Key 加密 |
| 媒体 | FFmpeg / ffprobe | 视频合成和媒体探测 |
| 测试 | pytest / pytest-asyncio / fakeredis | 单元与集成测试 |

## 3. 三个运行进程

### 3.1 API 进程

启动：

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

职责：

- 处理 `/api/v1` HTTP 请求。
- 登录、鉴权、资源归属校验。
- 创建 Job 和业务占位记录。
- 提交 PostgreSQL 事务。
- 提交后向 Redis 发布 SSE 唤醒消息。
- 提供普通查询、分页、上传票据、下载票据、SSE 流。
- 不执行耗时 AI 任务，不等待模型长时间生成。

### 3.2 Worker 进程

启动：

```powershell
.\.venv\Scripts\python.exe -m app.worker_main
```

职责：

- 从 Arq/Redis 消费 `execute_job` 消息。
- 用 PostgreSQL 行锁领取 Job。
- 执行已注册的 Job Handler。
- 更新阶段、进度、JobAttempt 和租约。
- 调用 AI、图片、视频 Provider。
- 写入业务结果和 SSE 事件。

### 3.3 Maintenance 进程

启动：

```powershell
.\.venv\Scripts\python.exe -m app.maintenance_main
```

职责：

- 扫描 `PENDING/QUEUED` Job 并投递到 Arq。
- 恢复过期 Worker 租约。
- 轮询外部 ProviderTask。
- 继续处理待删除资源。
- 清理替换历史、过期事件、幂等记录和临时文件。
- 把已经过期的媒体对象标记为待删除并在安全时物理删除。

重要：如果只启动 API，不启动 Maintenance，新 Job 通常不会进入 Arq；如果只启动 Maintenance，不启动 Worker，Job 会进入队列但没有执行者。

## 4. 运行拓扑

```mermaid
flowchart LR
  FE[浏览器]
  API[API 进程]
  PG[(PostgreSQL)]
  Redis[(Redis)]
  Worker[Worker 进程]
  Maint[Maintenance 进程]
  MinIO[(MinIO)]
  Provider[LLM / 图片 / 视频供应商]

  FE -->|REST| API
  FE -->|SSE| API
  FE -->|预签名 PUT/GET| MinIO

  API --> PG
  API -->|事件唤醒| Redis
  API -->|预签名| MinIO

  Maint --> PG
  Maint -->|扫描、投递| Redis
  Maint -->|轮询 ProviderTask| Provider
  Maint --> MinIO

  Redis -->|Arq 队列| Worker
  Worker --> PG
  Worker --> MinIO
  Worker --> Provider

  Provider -->|生成结果| Worker
  Provider -->|生成结果| Maint
```

### 4.1 各基础设施的权威边界

| 组件 | 负责 | 不负责 |
| --- | --- | --- |
| PostgreSQL | 业务事实、Job 状态、事件事实、锁、幂等记录 | 文件正文、队列唤醒 |
| Redis | Arq 队列、SSE Pub/Sub 唤醒 | 业务事实、长期事件存储、分布式锁 |
| MinIO | 小说、图片、视频等二进制对象 | 权限、引用关系、业务状态 |
| Worker 内存 | 单进程资源并发信号量 | 跨进程全局并发控制 |
| 外部 Provider | 模型生成和异步任务执行 | 平台 Job 状态事实 |

## 5. 本地启动

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
docker compose up -d postgres redis minio
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
.\.venv\Scripts\python.exe -m app.worker_main
.\.venv\Scripts\python.exe -m app.maintenance_main
```

常用地址：

- API：`http://localhost:8000`
- Swagger：`http://localhost:8000/docs`
- ReDoc：`http://localhost:8000/redoc`
- 健康检查：`/api/v1/health/live`、`/api/v1/health/ready`
- MinIO API：`http://localhost:9000`
- MinIO Console：`http://localhost:9001`

环境变量参考：[.env.example](../.env.example)

### 5.1 关键默认值

| 配置 | 默认值 | 作用 |
| --- | --- | --- |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | 30 分钟 | Access Token 有效期 |
| `REFRESH_TOKEN_EXPIRE_DAYS` | 1 天 | Refresh 会话有效期 |
| `DB_POOL_SIZE` | 10 | PostgreSQL 连接池基础连接 |
| `DB_MAX_OVERFLOW` | 20 | 连接池溢出连接 |
| `JOB_LEASE_SECONDS` | 90 秒 | Worker 租约 |
| `JOB_LEASE_RENEW_SECONDS` | 25 秒 | Worker 心跳续约间隔 |
| `JOB_DISPATCH_SCAN_SECONDS` | 20 秒 | Dispatcher 和 Maintenance 周期 |
| `WORKER_MAX_JOBS` | 8 | 单个 Arq Worker 进程最大并发 Job |
| `WORKER_JOB_TIMEOUT_SECONDS` | 3600 秒 | Arq 单 Job 最大执行时间 |
| `LLM_CONCURRENCY` | 8 | LLM Job 进程内并发 |
| `IMAGE_CONCURRENCY` | 4 | 图片 Job 进程内并发 |
| `VIDEO_CONCURRENCY` | 2 | 视频 Job 进程内并发 |
| `MEDIA_CONCURRENCY` | 2 | FFmpeg/媒体 Job 进程内并发 |
| `PROVIDER_POLL_INTERVAL_SECONDS` | 10 秒 | 正常的 Provider 轮询间隔 |
| `PROVIDER_UNKNOWN_RECONCILE_SECONDS` | 30 秒 | UNKNOWN 对账间隔 |
| `SSE_HEARTBEAT_SECONDS` | 20 秒 | SSE 心跳 |
| `SSE_MAX_CONNECTION_SECONDS` | 1800 秒 | 单条 SSE 连接最长寿命 |
| `SSE_EVENT_RETENTION_DAYS` | 7 天 | SSE 事件保留时间 |
| `SOFT_DELETE_RETENTION_DAYS` | 7 天 | 回收站保留时间 |

## 6. 目录结构

```text
app/
  ai/                 Prompt、AI Schema、模型调用、定价
  api/                FastAPI 依赖、v1 路由聚合、健康检查
  core/               配置、错误、响应、日志、安全、幂等、HTTP 防护
  db/                 SQLAlchemy Base、Session、模型、Alembic 迁移
  media/              MinIO、文件解析、FFmpeg、AIGC 标识、媒体引用
  modules/            按业务域拆分的 router/service/repository/schema
  providers/          Provider Adapter、Custom HTTP 协议、Mock
  realtime/           SSE 事件、Redis Pub/Sub、流式路由
  tasks/              Worker、Dispatcher、Maintenance、并发、Handler
  utils/              时间和 JSON 工具
```

业务模块通常遵循：

```text
router.py       HTTP 入参、认证、幂等、事务边界
schemas.py      API DTO
service.py      业务规则、事务、Job 创建
repository.py   查询与行锁
```

## 7. API 请求生命周期

```mermaid
sequenceDiagram
  participant C as Client
  participant R as Router
  participant S as Service
  participant DB as PostgreSQL
  participant Bus as Redis Pub/Sub

  C->>R: HTTP + Bearer + Idempotency-Key
  R->>R: 解析 DTO、认证、幂等检查
  R->>S: 调用业务 Service
  S->>DB: 行锁、业务写入、Job、SSE Event
  S->>DB: commit
  S-->>R: 业务结果 / JobAccepted
  R->>Bus: 提交后发布 event_id
  R-->>C: 200/201/202 + 统一信封
```

关键点：

- 业务事务先提交 PostgreSQL。
- Redis 通知失败不能回滚已经提交的业务事务。
- SSE 事件本身保存在 PostgreSQL，Redis 只做“有新事件”的唤醒。

## 8. API 约定

### 8.1 前缀

默认：

```text
/api/v1
```

路由聚合：[app/api/v1/router.py](../app/api/v1/router.py)

### 8.2 成功响应

```json
{
  "code": 200,
  "message": "成功",
  "data": {}
}
```

实现：[app/core/response.py](../app/core/response.py)

### 8.3 分页

请求参数：

```text
page=1
page_size=20
```

响应：

```json
{
  "items": [],
  "total": 0,
  "page": 1,
  "page_size": 20
}
```

### 8.4 错误响应

```json
{
  "code": 409,
  "message": "任务已进入终态",
  "data": {
    "error_code": "RESOURCE_STATE_CONFLICT",
    "retryable": false,
    "details": {},
    "trace_id": "..."
  }
}
```

业务异常必须使用 `AppError` 或子类。未知异常统一转换为 500，不把内部堆栈返回给客户端。

### 8.5 路由模块

| 模块 | 主要路径 |
| --- | --- |
| Auth | `/auth/*` |
| Projects | `/projects/*` |
| Novels | `/projects/{id}/novels/*`、`/novels/*` |
| Scripts | `/projects/{id}/scripts/*`、`/scripts/*` |
| Episodes | `/scripts/{id}/episodes`、`/episodes/*` |
| Storyboard | `/episodes/{id}/shots`、`/shots/*` |
| Assets | `/assets/*` |
| Images | `/assets/{id}/generate-image` |
| Videos | `/episodes/{id}/generate-video`、`/video-batches/*`、`/videos/*` |
| Jobs | `/jobs/*` |
| SSE | `/events/stream` |
| Costs | `/costs/*` |
| Model Configs | `/model-configs/*` |
| Preferences | `/preferences` |
| Prompts | `/prompts/*` |
| Resources | `/resources/*` |
| Replacements | 替换历史和下游重置 |

## 9. 认证与安全

### 9.1 Access Token

- JWT HS256。
- 默认 30 分钟。
- 包含 `sub`、`type=access`、`jti`、`iss`、`aud`、`exp`。
- 前端放在 `Authorization: Bearer ...`。

### 9.2 Refresh Token

- 高熵随机字符串。
- 后端只保存 SHA-256 摘要。
- 通过 HttpOnly Cookie 发送。
- 每次刷新都会旋转，旧会话标记作废。
- 会话按 token family 组织，检测旧 Token 重用会撤销整个 family。

相关文件：

- [app/modules/auth/service.py](../app/modules/auth/service.py)
- [app/core/security.py](../app/core/security.py)

### 9.3 密码和凭证

- 密码使用 Argon2。
- 模型 API Key 使用 `ENCRYPTION_KEY` 派生 Fernet 密钥后加密。
- API 返回模型配置时只返回掩码。
- 任务执行时从 Job 的模型快照引用配置并解密密钥。

### 9.4 Provider 安全

用户可配置自定义 HTTP Provider，因此必须防止 SSRF：

- 只允许 HTTP/HTTPS。
- 生产默认禁止明文 HTTP。
- 限制端口。
- 解析 DNS 后检查公网地址。
- 连接时固定到已验证 IP，避免 DNS 重绑定。
- 限制响应体大小和超时。
- 可通过 `PROVIDER_ALLOWED_HOSTS` 显式放行特定主机。

实现：[app/core/safe_http.py](../app/core/safe_http.py)

### 9.5 资源归属

认证只确认“你是谁”。每个业务模块还必须确认资源属于当前用户。

公共入口：[app/core/permissions.py](../app/core/permissions.py)

## 10. PostgreSQL

### 10.1 连接与 Session

[app/db/session.py](../app/db/session.py) 使用：

- `create_async_engine`
- asyncpg
- 连接池
- `AsyncSession`
- `autoflush=False`
- `expire_on_commit=False`

事务边界由 Service 显式控制。FastAPI 依赖只负责创建和关闭 Session。

### 10.2 JSONB

PostgreSQL 使用 JSONB，测试 SQLite 使用通用 JSON。

常见 JSONB 字段：

- `jobs.input_payload`
- `jobs.output_payload`
- `job_attempts.input_snapshot`
- `provider_tasks.request_payload`
- `model_configs.protocol_config`
- `media_objects.label_payload`
- `sse_events.payload`

### 10.3 迁移

迁移目录：

- `app/db/migrations/versions/`
- `app/db/migrations/sql/0001_upgrade.sql`

执行：

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
```

### 10.4 核心实体关系

```mermaid
erDiagram
  USER ||--o{ PROJECT : owns
  USER ||--o{ MODEL_CONFIG : configures
  PROJECT ||--o{ NOVEL : contains
  PROJECT ||--o{ SCRIPT : contains
  SCRIPT ||--o{ SCRIPT_VERSION : versions
  SCRIPT ||--o{ EPISODE : splits_into
  EPISODE ||--o{ EPISODE_VERSION : versions
  EPISODE ||--o{ SHOT : contains
  SHOT ||--o{ SHOT_VERSION : versions
  PROJECT ||--o{ ASSET : contains
  ASSET ||--o{ ASSET_VERSION : versions
  SHOT_VERSION ||--o{ SHOT_ASSET_RELATION : references
  ASSET_VERSION ||--o{ SHOT_ASSET_RELATION : referenced_by
  JOB ||--o{ JOB_ATTEMPT : attempts
  JOB ||--o{ PROVIDER_TASK : external_tasks
  EPISODE ||--o{ VIDEO_GENERATION_BATCH : generates
  VIDEO_GENERATION_BATCH ||--o{ VIDEO_SEGMENT : contains
  VIDEO_GENERATION_BATCH ||--o{ EPISODE_VIDEO : composes
  MEDIA_OBJECT ||--o{ ASSET_VERSION : image
  MEDIA_OBJECT ||--o{ VIDEO_SEGMENT : video
  MEDIA_OBJECT ||--o{ EPISODE_VIDEO : final_video
```

### 10.5 版本化设计

主要业务资源都有版本：

- `scripts` + `script_versions`
- `episodes` + `episode_versions`
- `shots` + `shot_versions`
- `assets` + `asset_versions`

主表保存：

- 当前版本号。
- 当前展示内容或当前引用。

版本表保存：

- 历史内容。
- 内容哈希。
- 来源版本。
- Prompt 版本。
- 创建人和创建时间。

编辑请求携带 `base_version`。如果服务端版本已变化，返回 `VERSION_CONFLICT`，避免静默覆盖。

### 10.6 常见表分组

认证与配置：

- `users`
- `auth_sessions`
- `model_configs`
- `user_preferences`
- `user_prompt_templates`

内容生产：

- `projects`
- `novels`
- `novel_chapters`
- `scripts`
- `script_versions`
- `episodes`
- `episode_versions`
- `shots`
- `shot_versions`
- `assets`
- `asset_versions`
- `shot_asset_relations`

异步任务：

- `jobs`
- `job_attempts`
- `provider_tasks`

媒体和视频：

- `media_objects`
- `video_generation_batches`
- `video_segments`
- `episode_videos`
- `cost_records`

可靠性与运维：

- `sse_events`
- `event_cursors`
- `idempotency_records`
- `deletion_batches`
- `graph_runs`

`graph_runs` 只是早期预留表，当前业务没有 LangGraph 执行链写入它。

## 11. Job 任务系统

### 11.1 什么是 Job

Job 是一条可追踪的持久化任务记录。它不是 Python 内存对象，也不是 Redis 消息。

数据库表：[app/db/models/job.py](../app/db/models/job.py)

关键字段：

| 字段 | 含义 |
| --- | --- |
| `job_type` | 业务任务类型 |
| `status` | 状态机状态 |
| `input_payload` | 创建任务时冻结的输入快照 |
| `output_payload` | 成功后的公开输出摘要 |
| `progress` | 0-100 |
| `stage` | 面向用户的阶段文案 |
| `worker_id` | 当前领取该 Job 的 Worker |
| `attempt_no` | 当前执行尝试次数 |
| `max_attempts` | 最大执行尝试次数 |
| `lease_expires_at` | 当前执行租约到期时间 |
| `last_heartbeat_at` | Worker 最近心跳 |
| `parent_job_id` | 用户重试生成的新 Job 指向原失败 Job |
| `error_code` | 机器可读错误码 |

### 11.2 什么是 Worker

Worker 是独立运行的进程，从 Redis/Arq 队列取任务并调用 Handler。

Worker 与 Job 的关系：

- 一个 Worker 进程可以并发执行多个 Job。
- 一个 Job 同一时刻只允许一个 Worker 持有有效租约。
- Worker 崩溃后，租约过期，由 Maintenance 恢复。

### 11.3 什么是 Arq

Arq 是基于 Redis 的 Python 异步任务队列，定位类似 Celery，但更轻量。

本项目只向 Arq 投递一个函数：

```python
execute_job(ctx, job_id)
```

队列消息只带 Job ID，完整业务输入从 PostgreSQL 读取。这避免队列消息成为业务事实源。

配置：

- `ARQ_QUEUE_NAME`
- `WORKER_MAX_JOBS`
- `WORKER_JOB_TIMEOUT_SECONDS`

入口：

- [app/tasks/worker.py](../app/tasks/worker.py)
- [app/tasks/arq_config.py](../app/tasks/arq_config.py)

### 11.4 Dispatcher

Dispatcher 不是单独常驻进程，它由 Maintenance 周期调用。

逻辑：

1. 扫描 `PENDING`。
2. 扫描超过一定时间仍未消费的 `QUEUED`。
3. 把 `PENDING` 转成 `QUEUED`。
4. 使用稳定 Arq Job ID 投递。
5. 重复投递不会创建两个消费实例。

稳定 ID 形式：

```text
moying:job:<job-id>:attempt-<attempt>
```

实现：[app/tasks/dispatcher.py](../app/tasks/dispatcher.py)

### 11.5 Job 状态机

定义：[app/modules/jobs/state_machine.py](../app/modules/jobs/state_machine.py)

```text
PENDING
  -> QUEUED
  -> RUNNING
  -> WAITING_PROVIDER
  -> SUCCEEDED / FAILED / CANCELLED
```

状态说明：

| 状态 | 含义 |
| --- | --- |
| `PENDING` | API 已创建 Job，等待 Dispatcher |
| `QUEUED` | 已进入或允许进入 Arq 队列 |
| `RUNNING` | Worker 已领取并持有租约 |
| `WAITING_PROVIDER` | 已提交外部异步任务，释放 Worker |
| `WAITING_REVIEW` | 预留的人工或外部审核等待状态，当前主流程很少使用 |
| `CANCELLING` | 已请求取消，等待安全停止点确认 |
| `SUCCEEDED` | 终态成功 |
| `FAILED` | 终态失败 |
| `CANCELLED` | 终态取消 |

同状态转换保持幂等。非法状态转换会抛 `INVALID_STATE_TRANSITION`。

### 11.6 Job 生命周期

```mermaid
sequenceDiagram
  participant FE
  participant API
  participant PG as PostgreSQL
  participant M as Maintenance
  participant R as Redis/Arq
  participant W as Worker
  participant P as Provider

  FE->>API: 创建 Job + Idempotency-Key
  API->>PG: Job=PENDING + SSEEvent=job.created
  API->>R: 提交后 Pub/Sub 唤醒
  API-->>FE: 202 + job_id

  M->>PG: 扫描 PENDING
  M->>PG: Job=QUEUED + SSEEvent=job.queued
  M->>R: enqueue execute_job(job_id)

  W->>PG: SELECT FOR UPDATE SKIP LOCKED
  W->>PG: Job=RUNNING, attempt+1, lease=now+90s
  W->>P: 执行业务或提交异步任务
  W->>PG: progress/stage 心跳

  alt 同步任务
    P-->>W: 结果
    W->>PG: 业务结果 + Job=SUCCEEDED
  else 异步 Provider
    W->>PG: ProviderTask=SUBMITTED
    W->>PG: Job=WAITING_PROVIDER, lease=null
    M->>PG: 查询 due ProviderTask
    M->>P: query_video
    P-->>M: SUCCEEDED/FAILED/RUNNING
    M->>PG: 更新片段和 Job 终态
  end

  PG-->>FE: SSE 推送事件
```

### 11.7 领取任务与行锁

Worker 领取逻辑：

```python
SELECT ... FOR UPDATE SKIP LOCKED
```

含义：

- `FOR UPDATE`：锁住该 Job 行，其他事务不能同时修改。
- `SKIP LOCKED`：如果该行已被其他事务锁住，直接跳过，不等待。

这解决“同一个 Job 被多个 Worker 同时领取”的问题。

实现：

- [app/modules/jobs/repository.py](../app/modules/jobs/repository.py)
- [app/modules/jobs/service.py](../app/modules/jobs/service.py)

### 11.8 什么是租约

租约是“某 Worker 暂时拥有这个 Job”的有效时间。

领取时：

```text
worker_id = 当前 Worker
lease_expires_at = now + JOB_LEASE_SECONDS
```

Worker 存活期间每隔 `JOB_LEASE_RENEW_SECONDS` 续约。

默认：

- 租约 90 秒。
- 每 25 秒心跳。

为什么需要租约：

- Worker 可能崩溃。
- 进程可能被部署系统杀掉。
- 机器可能断电。
- 数据库里的 `RUNNING` 不能永远卡住。

### 11.9 租约恢复

Maintenance 扫描：

```text
status=RUNNING AND lease_expires_at < now
```

处理：

- 当前 JobAttempt 标记失败。
- 清空旧 `worker_id` 和租约。
- 如果还有执行次数，重新设为 `QUEUED`，等待 Dispatcher。
- 如果次数耗尽，设为 `FAILED`。

未启动的 `CANCELLING` Job 会直接确认取消。

实现：[app/modules/jobs/lease_recovery.py](../app/modules/jobs/lease_recovery.py)

### 11.10 心跳

Worker 执行 Handler 时启动独立心跳协程：

- 使用独立 AsyncSession。
- 不共享 Handler 的数据库 Session。
- 定期续约。
- 如果发现领取关系失效，停止续约。

因为 `WAITING_PROVIDER` 会释放租约，所以外部任务等待期间不会持续占用 Worker。

### 11.11 取消

取消是协作式，不是强杀。

流程：

1. API 把 Job 改成 `CANCELLING`。
2. 向 ProviderTask 写取消请求。
3. Worker 在安全点调用 `context.check_cancel()`。
4. 已提交的外部任务可能需要 Provider 对账确认。
5. 最终进入 `CANCELLED`。

前端不能假设点击取消后立即释放所有资源。

### 11.12 重试

本项目有三类重试：

1. **Handler 内部瞬时重试**
   - 例如 LLM JSON 校验失败、Provider 超时。
   - 使用用户偏好中的 `transient_retry_limit` 和退避秒数。

2. **租约过期后的执行重试**
   - Worker 崩溃时，Dispatcher 可重新投递。
   - 受 `max_attempts` 限制。

3. **用户手动重试**
   - 只允许特定失败错误码。
   - 创建新的 Job，并让 `parent_job_id` 指向原 Job。
   - 同一失败 Job 不能无限产生多个重试子任务。

重试规则：[app/modules/jobs/retry_policy.py](../app/modules/jobs/retry_policy.py)

### 11.13 JobAttempt

每次 Worker 成功领取并开始执行，都会创建 `JobAttempt`。

用途：

- 审计每次执行。
- 记录 Worker ID。
- 记录开始和结束时间。
- 记录失败错误码。
- 任务中心展示执行历史。

### 11.14 锁和并发

项目里说的“锁”要区分：

#### PostgreSQL 行锁

- Job 领取。
- Job 状态更新。
- ProviderTask 轮询领取。
- 软删除和媒体清理。
- 模型默认配置切换。
- SSE 全局事件游标。

这些锁能跨进程、跨机器生效。

#### Worker 进程内信号量

[app/tasks/concurrency.py](../app/tasks/concurrency.py) 按资源类型限制并发：

- LLM
- 图片
- 视频
- FFmpeg/媒体

默认值来自：

- `LLM_CONCURRENCY`
- `IMAGE_CONCURRENCY`
- `VIDEO_CONCURRENCY`
- `MEDIA_CONCURRENCY`

这不是 Redis 分布式锁。每个 Worker 进程各有一套信号量。部署多个 Worker 进程时，总并发是各进程之和。

#### SSE 事件游标锁

写入 SSE 事件时锁住 `event_cursors` 的 `global` 行，保证先提交的事务拥有较小的全局事件 ID。

#### 当前没有 Redis 分布式锁

Redis 只用于 Arq 队列和 Pub/Sub。业务互斥主要依赖 PostgreSQL 行锁、唯一约束和状态机。

### 11.15 幂等

写接口要求：

```http
Idempotency-Key: <key>
```

保存内容：

- 用户 ID。
- 接口标识。
- 幂等键。
- 请求体哈希。
- 状态：`IN_PROGRESS / COMPLETED / FAILED`。
- 原响应状态和响应体。

重复请求：

- 请求体相同且已完成：返回原响应。
- 请求体不同：`IDEMPOTENCY_KEY_REUSED`。
- 仍在处理中：短时间等待，超时返回冲突。

幂等记录随后由 Maintenance 清理。

## 12. Maintenance 周期任务

主循环：[app/tasks/maintenance.py](../app/tasks/maintenance.py)

每 `JOB_DISPATCH_SCAN_SECONDS` 执行一轮：

1. Dispatcher 投递 PENDING/漏消费 QUEUED。
2. 恢复过期租约。
3. 轮询 ProviderTask。
4. 继续待删除资源。
5. 清理过期替换历史。
6. 标记过期媒体待删除，执行安全引用扫描和物理删除。
7. 清理过期 Checkpoint、临时文件、SSE 事件、幂等记录。

Maintenance 在架构中非常重要。它不是“可选定时脚本”，而是任务投递和外部 Provider 对账的核心进程。

## 13. ProviderTask 轮询

### 13.1 为什么需要轮询

LLM 通常同步返回。图片生成可能同步返回图片。

视频模型通常异步：

1. 提交任务，返回供应商任务 ID。
2. 供应商后台生成。
3. 平台定时查询状态。
4. 成功后下载视频并保存到 MinIO。

### 13.2 ProviderTask 状态

```text
CREATED
  -> SUBMITTED
  -> RUNNING
  -> SUCCEEDED / FAILED / CANCELLED
```

另有：

- `UNKNOWN`：结果未知，必须对账，不能盲目重提。
- `CANCEL_REQUESTED`：已请求取消，等待最终状态。

### 13.3 轮询范围

Maintenance 查询：

```text
status IN (SUBMITTED, RUNNING, UNKNOWN, CANCEL_REQUESTED)
AND next_poll_at <= now
```

使用 `FOR UPDATE SKIP LOCKED` 领取待查询任务。

### 13.4 为什么 UNKNOWN 不重提

如果提交请求超时，供应商可能已经接收任务，也可能没有接收。

直接重提可能导致：

- 重复扣费。
- 生成多个视频。
- 同一片段结果冲突。

因此进入 `UNKNOWN` 后只通过供应商任务 ID 查询和对账。没有任务 ID 时继续延迟对账。

### 13.5 轮询结果处理

- 仍在运行：更新 `next_poll_at`。
- 成功：下载结果、写 MinIO、执行 AIGC 标识、更新 VideoSegment。
- 失败：标记 ProviderTask 和 VideoSegment 失败。
- 全部片段终态：结束关联 Job。

实现：[app/modules/provider_tasks/poller.py](../app/modules/provider_tasks/poller.py)

## 14. SSE 详细设计

### 14.1 SSE 是什么

SSE 是 Server-Sent Events：

- 客户端保持一条 HTTP 连接。
- 服务端单向推送文本事件。
- 适合任务进度、通知等场景。

本项目 SSE 不是纯内存广播。事件先保存到 PostgreSQL，再通过 Redis Pub/Sub 唤醒正在连接的客户端。

### 14.2 为什么不用 Redis 保存事件

Redis Pub/Sub：

- 不是持久化队列。
- 客户端断开期间消息会丢失。
- 不能承担可靠补偿。

因此：

- PostgreSQL `sse_events` 是事件事实源。
- Redis 只告诉 SSE 进程“有新事件，请查询数据库”。

### 14.3 事件模型

`sse_events`：

| 字段 | 含义 |
| --- | --- |
| `id` | 全局递增事件 ID |
| `user_id` | 事件所属用户 |
| `project_id` | 可选项目 |
| `job_id` | 可选 Job |
| `event_type` | `job.progress` 等 |
| `payload` | 事件 JSON |
| `expires_at` | 保留截止时间 |

`event_cursors`：

- `stream_name=global`
- `last_id`

写入事件时锁住全局游标行，确保事件 ID 顺序与提交顺序一致。

实现：

- [app/db/models/event.py](../app/db/models/event.py)
- [app/realtime/event_service.py](../app/realtime/event_service.py)
- [app/realtime/event_bus.py](../app/realtime/event_bus.py)

### 14.4 事件写入路径

```text
Job 状态修改
  -> EventService.stage_event()
  -> INSERT sse_events
  -> UPDATE event_cursors
  -> 与 Job 修改同一 PostgreSQL 事务
  -> commit
  -> Redis publish({user_id, event_id})
```

关键设计：Job 状态和 SSE 事件同事务提交。不会出现业务成功但事件永远没写入的情况。

### 14.5 Job 事件载荷

```json
{
  "job_id": "uuid",
  "project_id": "uuid-or-null",
  "status": "RUNNING",
  "stage": "模型生成中",
  "progress": 45,
  "waiting_reason": null,
  "error_code": null,
  "ts": "2026-12-01T12:00:00+00:00"
}
```

### 14.6 事件类型

当前定义：

- `job.created`
- `job.queued`
- `job.started`
- `job.progress`
- `job.stage_changed`
- `job.waiting_provider`
- `job.waiting_review`
- `job.succeeded`
- `job.failed`
- `job.cancelling`
- `job.cancelled`

前端还会处理 `asset.created`、`video.created` 等业务事件。

### 14.7 SSE HTTP 流

路由：

```text
GET /api/v1/events/stream
```

请求参数：

- `Authorization`：必须。
- `Last-Event-ID`：可选，断线恢复用。

响应头：

- `Content-Type: text/event-stream`
- `Cache-Control: no-cache`
- `X-Accel-Buffering: no`
- `Connection: keep-alive`

服务端循环：

1. 校验游标是否已过期。
2. 发送 `: connected` 注释。
3. 查询游标之后的新事件。
4. 有事件则按 ID 顺序发送。
5. 没事件则等待 Redis Pub/Sub。
6. 等待超时则发送 `: heartbeat`。
7. 达到 `SSE_MAX_CONNECTION_SECONDS` 后结束，让客户端重连。

每次数据库读取后都会 rollback/释放事务，避免长连接一直占着数据库事务。

实现：[app/realtime/sse_router.py](../app/realtime/sse_router.py)

### 14.8 SSE 文本格式

```text
id: 123
event: job.progress
data: {"job_id":"...","status":"RUNNING","progress":45}

```

两个换行表示一个事件结束。

### 14.9 补偿接口

路径：

```text
GET /api/v1/jobs/events?after_id=123
```

返回：

```json
{
  "items": [],
  "next_after_id": 123,
  "has_more": false
}
```

客户端短时断线后，用最后事件 ID 拉取漏掉的事件。

### 14.10 游标过期

事件只保留 `SSE_EVENT_RETENTION_DAYS` 天。

如果客户端游标早于当前保留边界：

```text
EVENT_CURSOR_EXPIRED
```

客户端应：

1. 清空事件游标。
2. 重新拉取业务快照。
3. 重新连接 SSE。

### 14.11 SSE 和轮询的分工

SSE：

- 低延迟更新 Job 阶段、进度和终态。
- 唤醒前端刷新缓存。

REST 轮询：

- 前端活动 Job 每 5 秒拉详情兜底。
- 任务中心列表每 8 秒刷新。
- SSE 丢失时仍能最终收敛到正确状态。

补偿接口：

- 断线后追平 PostgreSQL 中未处理事件。

### 14.12 SSE 可靠性总结

```text
PostgreSQL 保证事实和事件不丢
Redis Pub/Sub 保证在线连接被及时唤醒
Last-Event-ID 保证短时可恢复
补偿接口保证断线后可追平
REST 轮询保证最终兜底
```

## 15. AI 生产架构与 Agent 边界

### 15.1 项目是否使用 LangChain / LangGraph

当前不使用。

证据：

- `pyproject.toml` 没有 `langchain` 或 `langgraph` 依赖。
- 业务入口是固定 Job Handler。
- AI 编排是 Python 类中的显式顺序调用。
- `app/db/models/workflow.py` 的 `GraphRun` 只是预留 schema，当前没有执行链写入。

### 15.2 什么是 Agent

一般意义上，Agent 是可自主决定下一步动作的模型系统，通常包含：

- 规划。
- 工具选择。
- 多轮执行。
- 状态记忆。
- 根据工具结果继续决策。

本项目没有自主 Agent 循环。

更准确的说法是：

```text
固定角色 Prompt + 显式业务 Pipeline + Pydantic 结构化输出
```

模型像不同岗位，但不能自己决定调用哪个业务工具。

### 15.3 固定角色

小说解析：

- Novel Analyst。

剧本：

- Script Writer。
- Script Reviewer。

拆集：

- Episode Splitter。

分镜：

- Storyboard Planner。
- Storyboard Writer。
- Asset Extractor。
- Content Moderator。
- Storyboard Reviewer。

### 15.4 Prompt 管理

Prompt 文件位于：

```text
app/ai/prompts/
```

Prompt Registry：

- 集中注册 `prompt_key + version`。
- 文件模板。
- 输入/输出 Schema 名称。
- 用户覆盖。
- 任务开始时冻结快照。

用户可管理的 Prompt：

- `script.writer`
- `storyboard.writer`
- `asset.extract`

系统固定规则不能被用户 Prompt 覆盖。

### 15.5 LLMClient

实现：[app/ai/services/llm_client.py](../app/ai/services/llm_client.py)

职责：

1. 解析用户模型配置或 Job 模型快照。
2. 渲染 Prompt。
3. 把 Pydantic JSON Schema 附到 Prompt。
4. 调用 Provider Adapter。
5. 校验 JSON。
6. 用 Pydantic 校验输出结构。
7. 遇到结构错误时有限重试。
8. 返回模型、用量、结果。

模型不能直接返回任意数据库写入指令。业务代码拿到结构化结果后再自行写数据库。

### 15.6 模型快照

创建 Job 时会冻结：

- `model_config_id`
- `provider`
- `adapter_version`
- `capability_version`
- `model_type`
- `model_name`
- `base_url`
- `protocol_config`
- `price_snapshot`

这样任务执行期间用户修改模型配置，不会让旧任务突然换模型。

实现：[app/ai/services/model_resolver.py](../app/ai/services/model_resolver.py)

### 15.7 审核和修订

不是让模型无限自循环，而是代码控制有限轮次：

- Writer 生成。
- Reviewer 审核。
- `NEEDS_REVISION` 时带反馈再生成。
- 达到版本上限后停止。
- `REJECTED` 直接失败。
- 所有模型调用记录成本。

## 16. Provider Adapter 和自定义 HTTP

### 16.1 ProviderAdapter

统一接口：[app/providers/base.py](../app/providers/base.py)

能力：

- 连接测试。
- LLM JSON 生成。
- 图片生成。
- 视频提交。
- 视频查询。

业务层只依赖 Adapter 接口，不直接依赖供应商 SDK。

### 16.2 当前注册

[app/providers/registry.py](../app/providers/registry.py) 注册：

- `custom-http`
- `mock`，仅非生产环境

### 16.3 custom-http

[app/providers/custom_http.py](../app/providers/custom_http.py)

通过声明式 `protocol_config` 适配任意 HTTP JSON API：

- Endpoint URL。
- HTTP Method。
- Headers。
- Auth 位置。
- 请求模板。
- 响应字段路径。
- 用量路径。
- 视频提交、查询、下载协议。
- 媒体字段映射。

`{{prompt}}`、`{{messages}}`、`{{model_name}}` 等模板变量在运行时渲染。

### 16.4 安全 HTTP

所有用户配置 Provider 请求走 `SafeHttpClient`：

- 校验 URL。
- 校验 DNS。
- 防止内网访问。
- 固定已验证 IP。
- 响应大小上限。
- 连接、读取和总超时。

## 17. MinIO 与媒体

### 17.1 MinIO 是什么

MinIO 是兼容 S3 的对象存储，适合保存：

- 小说文件。
- 资产图片。
- 视频片段。
- 整集视频。
- 音频。
- AIGC 标识派生副本。

数据库中只存对象引用和元数据，文件正文放 MinIO。

实现：[app/media/storage.py](../app/media/storage.py)

### 17.2 Presigned URL

后端使用 MinIO 凭证生成短期 URL：

- PUT：浏览器直传。
- GET：预览或下载。

浏览器不接触长期 MinIO 密钥。

### 17.3 小说上传流程

1. `POST /projects/{id}/novels/upload`
2. 后端创建 `MediaObject=UPLOADING`、`Novel=UPLOADING`。
3. 返回预签名 PUT。
4. 浏览器直传 MinIO。
5. `POST /novels/{id}/complete-upload`
6. 后端 HEAD 校验大小和 MIME。
7. 后端读取文件，校验扩展名、文件签名、内容。
8. `MediaObject=READY`、`Novel=UPLOADED`。
9. 创建 `PARSE_NOVEL` Job 后进入 `PARSING`。

涉及文件：

- [app/modules/novels/service.py](../app/modules/novels/service.py)
- [app/utils/file_validation.py](../app/utils/file_validation.py)

### 17.4 图片上传流程

资产图片使用类似流程：

1. 创建图片上传票据。
2. 浏览器直传。
3. 完成上传。
4. 后端校验并创建 `AssetVersion` 的媒体引用。

### 17.5 生成媒体

Worker 从 Provider 收到图片或视频后：

1. 上传原始结果到 MinIO。
2. 创建 `MediaObject`。
3. 执行 AIGC 标识策略。
4. 创建派生对象或标记不适用。
5. 业务表绑定可下载媒体。

### 17.6 AIGC 标识门禁

[app/media/aigc_label_service.py](../app/media/aigc_label_service.py)

规则：

- 需要标识的媒体必须 `APPLIED`。
- 不需要标识的媒体必须记录服务端“不适用”判定。
- 未通过标识的媒体禁止预览和下载。
- 标识失败的对象仍保留，便于审计和重试。

### 17.7 媒体引用保护

删除业务资源时不能直接删除共享媒体。

物理删除前检查：

- Novel。
- AssetVersion。
- VideoSegment。
- EpisodeVideo。
- 其他派生 MediaObject。

实现：[app/media/reference_service.py](../app/media/reference_service.py)

## 18. FFmpeg 视频合成

合成 Job：

```text
COMPOSE_EPISODE_VIDEO
```

流程：

1. 校验片段属于同一批次、同一剧集、都已成功。
2. 校验片段媒体通过 AIGC 下载门禁。
3. 从 MinIO 下载片段到临时目录。
4. 可选下载音轨。
5. 使用 FFmpeg concat。
6. 统一缩放、补边、帧率和 H.264/AAC 编码。
7. ffprobe 读取时长、分辨率、编码。
8. 合成结果上传 MinIO。
9. 执行 AIGC 标识。
10. `EpisodeVideo=READY`。

实现：

- [app/tasks/handlers/compose_video.py](../app/tasks/handlers/compose_video.py)
- [app/media/ffmpeg_service.py](../app/media/ffmpeg_service.py)

当前固定模板尚未启用字幕烧录。`subtitle_enabled=true` 会被拒绝。

## 19. 七类 Job Handler

注册表：[app/tasks/handlers/build.py](../app/tasks/handlers/build.py)

### 19.1 `PARSE_NOVEL`

触发：

```text
POST /novels/{novel_id}/parse
```

Handler：[app/tasks/handlers/novel_parse.py](../app/tasks/handlers/novel_parse.py)

执行：

- 从 MinIO 读取小说。
- 校验文件。
- 提取纯文本。
- 规范化并识别章节。
- 分块调用 Novel Analyst。
- 合并结构化故事分析。
- 保存章节、全文和元数据。
- 更新 `Novel=PARSED`。

### 19.2 `GENERATE_SCRIPT`

触发：

```text
POST /projects/{project_id}/scripts/generate
```

Handler：[app/tasks/handlers/script_generate.py](../app/tasks/handlers/script_generate.py)

Pipeline：[app/ai/services/script_generation.py](../app/ai/services/script_generation.py)

执行：

- 读取小说故事分析。
- Writer 生成 Markdown 剧本。
- 校验集数和 Markdown 结构。
- Reviewer 审核。
- 根据反馈有限修订。
- 保存 `ScriptVersion`。
- 更新主 `Script`。

### 19.3 `SCRIPT_SPLIT_EPISODES`

触发：

```text
POST /scripts/{script_id}/split-episodes
```

Handler：[app/tasks/handlers/episode_split.py](../app/tasks/handlers/episode_split.py)

执行：

- 固定输入剧本版本。
- 调用 Episode Splitter。
- 校验集数。
- 创建或更新 Episode。
- 为每集写 `EpisodeVersion`。
- 可选清理原下游分镜、资产和视频数据。

### 19.4 `STORYBOARD_SPLIT`

触发：

```text
POST /episodes/{episode_id}/split-shots
```

Handler：[app/tasks/handlers/storyboard_split.py](../app/tasks/handlers/storyboard_split.py)

Pipeline：[app/ai/services/storyboard_generation.py](../app/ai/services/storyboard_generation.py)

执行：

- Planner 规划节奏。
- Writer 生成镜头。
- 校验镜头数量、总时长和单镜头上限。
- Asset Extractor 提取角色、场景、道具。
- Content Moderator 审核敏感内容。
- Reviewer 审核镜头可用性。
- 保存 Shot、ShotVersion、Asset、AssetVersion 和引用关系。

### 19.5 `IMAGE_GENERATION`

触发：

```text
POST /assets/{asset_id}/generate-image
```

Handler：[app/tasks/handlers/image_generation.py](../app/tasks/handlers/image_generation.py)

执行：

- 解析图片模型快照。
- 复用已有合格图片，或调用 Provider。
- 瞬时失败有限重试。
- 保存图片到 MinIO。
- 执行 AIGC 标识。
- 更新 Asset 和 AssetVersion。
- 记录成本。

### 19.6 `VIDEO_GENERATION_BATCH`

触发：

```text
POST /episodes/{episode_id}/generate-video
```

Handler：[app/tasks/handlers/video_generation.py](../app/tasks/handlers/video_generation.py)

执行：

- 固定 EpisodeVersion、ShotVersion、Prompt、参考媒体和模型快照。
- Segment Planner 按 5 秒/10 秒等能力档位规划片段。
- 创建 VideoGenerationBatch 和 VideoSegment。
- 提交 ProviderTask。
- Job 进入 `WAITING_PROVIDER` 并释放租约。
- Maintenance 轮询外部任务。
- 成功后下载并标识视频片段。

### 19.7 `COMPOSE_EPISODE_VIDEO`

触发：

```text
POST /video-batches/{batch_id}/compose
```

Handler：[app/tasks/handlers/compose_video.py](../app/tasks/handlers/compose_video.py)

执行：

- 校验片段。
- FFmpeg 合成。
- 上传整集视频。
- AIGC 标识。
- 更新 EpisodeVideo。

## 20. 完整业务链路

### 20.1 新建项目到成片

```text
注册 / 登录
  -> 创建项目
  -> 申请小说预签名上传
  -> 浏览器直传 MinIO
  -> complete-upload 校验
  -> PARSE_NOVEL
  -> GENERATE_SCRIPT
  -> SCRIPT_SPLIT_EPISODES
  -> STORYBOARD_SPLIT
  -> IMAGE_GENERATION（资产图）
  -> VIDEO_GENERATION_BATCH（视频片段）
  -> COMPOSE_EPISODE_VIDEO（整集成片）
  -> 视频库下载
```

### 20.2 数据如何逐层派生

```text
Novel
  -> novel analysis + chapters
  -> Script + ScriptVersion
  -> Episode + EpisodeVersion
  -> Shot + ShotVersion
  -> Asset + AssetVersion + ShotAssetRelation
  -> VideoGenerationBatch + VideoSegment
  -> EpisodeVideo
```

上游重新生成时，系统要检查活动下游 Job，并要求显式确认清理下游数据，避免静默覆盖。

## 21. 删除、回收站和替换历史

### 21.1 软删除

资源删除先写：

- `deleted_at`
- `deleted_by`
- `deletion_batch_id`
- `purge_after`

默认保留 `SOFT_DELETE_RETENTION_DAYS` 天。

### 21.2 活动 Job 阻止删除

如果资源仍有 PENDING/RUNNING/WAITING/CANCELLING Job：

- 删除返回 `PENDING`。
- 系统请求协作式取消。
- Maintenance 等待 Job 结束后续办。

### 21.3 物理清理

超过保留期后：

1. 标记媒体 `DELETE_PENDING`。
2. 扫描所有业务引用和派生关系。
3. 无引用才删除 MinIO 对象。
4. 有引用则保留并继续保护。

### 21.4 替换历史

重新拆集或重新生成分镜前，可归档下游数据并记录替换批次。这样保留审计和清理能力，而不是直接消失。

## 22. 成本记录

表：`cost_records`

LLM：

- input tokens。
- output tokens。
- provider-reported 金额或本地价格目录估算。

图片：

- image count。
- provider-reported 金额。

视频：

- video seconds。
- provider-reported 金额。

没有可靠金额时，不伪造成本。

实现：

- [app/modules/costs/service.py](../app/modules/costs/service.py)
- [app/ai/pricing/catalog.py](../app/ai/pricing/catalog.py)

## 23. 日志与可观测性

- 每个请求有 `X-Request-ID`。
- 业务错误响应包含 `trace_id`。
- 结构化日志使用 structlog。
- Job 日志包含 `job_id`、`job_type`、`attempt_no`。
- JobAttempt 和 ProviderTask 提供数据库级审计。
- SSE 事件 ID 提供任务状态时间线。

当前没有完整 Prometheus 指标、Tracing 后端或集中告警配置。生产环境需要额外接入。

## 24. 测试

运行：

```powershell
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m ruff check app tests scripts
.\.venv\Scripts\python.exe -m ruff format --check app tests scripts
```

测试重点：

- Job 状态机、租约、重试。
- 幂等。
- SSE 顺序和补偿。
- Auth 和权限。
- 文件校验。
- Provider Custom HTTP。
- Safe HTTP。
- Prompt 和 AI Schema。
- 视频重试和媒体引用。
- 软删除与恢复。
- 数据库迁移。

PostgreSQL 并发迁移测试需要 `TEST_DATABASE_URL`。

## 25. 部署注意事项

Dockerfile 默认启动 API：

```text
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

生产至少需要三个进程：

```text
API         -> uvicorn app.main:app
Worker      -> python -m app.worker_main
Maintenance -> python -m app.maintenance_main
```

可以使用同一个镜像，通过不同启动命令运行。

还需要：

- PostgreSQL 持久卷。
- Redis 可用。
- MinIO 持久卷和正确公网预签名地址。
- `SECRET_KEY`、`ENCRYPTION_KEY` 独立配置。
- `MINIO_ENDPOINT` 用于服务端访问。
- `MINIO_PUBLIC_ENDPOINT` 用于浏览器预签名 URL。
- `PROVIDER_ALLOWED_HOSTS`、端口和超时策略。
- FFmpeg/ffprobe。

`docker-compose.yml` 当前只启动基础设施，不自动启动 API、Worker、Maintenance。

## 26. 初学者排障手册

### 26.1 创建任务后一直 PENDING

检查：

- Maintenance 是否运行。
- Redis 是否可连接。
- `JOB_DISPATCH_SCAN_SECONDS` 是否过大。
- Dispatcher 日志是否出现 `job_enqueue_failed`。

### 26.2 一直 QUEUED

检查：

- Worker 是否运行。
- Worker 队列名是否与 API 一致。
- Redis 中 Arq 队列是否有消息。
- Worker 日志是否出现 Handler 未注册。

### 26.3 一直 RUNNING

检查：

- Worker 是否崩溃。
- `lease_expires_at` 是否过期。
- Maintenance 租约恢复是否运行。
- JobAttempt 最后状态。

### 26.4 一直 WAITING_PROVIDER

检查：

- ProviderTask 的 `next_poll_at`。
- Maintenance ProviderPoller 是否运行。
- 供应商任务 ID 是否为空。
- Provider 查询是否超时或返回 UNKNOWN。

### 26.5 SSE 不更新

检查：

- `/api/v1/events/stream` 是否 200 且保持连接。
- Redis Pub/Sub 是否正常。
- `sse_events` 是否持续写入。
- `Last-Event-ID` 是否过期。
- 前端是否已进入 5 秒轮询。

### 26.6 上传成功但 complete-upload 失败

检查：

- `MINIO_PUBLIC_ENDPOINT` 是否浏览器可访问。
- 上传的 `Content-Type` 是否一致。
- 文件大小是否一致。
- 文件签名是否合法。
- 校验和是否一致。

## 27. 当前架构边界和已知限制

- 没有 LangChain/LangGraph。
- 没有自主 Agent、工具调用循环或长期记忆。
- `GraphRun` 是预留表，不是当前运行链。
- 没有 Redis 分布式锁。
- Worker 信号量是进程内限制，不是全局限制。
- 没有 Celery。
- 没有 Kubernetes 清单。
- 没有内置 Prometheus/Tracing 后端。
- 字幕烧录尚未启用。
- Docker Compose 只覆盖基础设施。
- 生产必须单独部署 API、Worker、Maintenance。

## 28. 关键文件索引

| 关注点 | 文件 |
| --- | --- |
| 配置 | [app/core/config.py](../app/core/config.py) |
| API 入口 | [app/main.py](../app/main.py) |
| Worker 入口 | [app/worker_main.py](../app/worker_main.py) |
| Maintenance 入口 | [app/maintenance_main.py](../app/maintenance_main.py) |
| 路由聚合 | [app/api/v1/router.py](../app/api/v1/router.py) |
| DB Session | [app/db/session.py](../app/db/session.py) |
| Job 模型 | [app/db/models/job.py](../app/db/models/job.py) |
| Job 状态机 | [app/modules/jobs/state_machine.py](../app/modules/jobs/state_machine.py) |
| Job 服务 | [app/modules/jobs/service.py](../app/modules/jobs/service.py) |
| 租约恢复 | [app/modules/jobs/lease_recovery.py](../app/modules/jobs/lease_recovery.py) |
| Dispatcher | [app/tasks/dispatcher.py](../app/tasks/dispatcher.py) |
| Worker | [app/tasks/worker.py](../app/tasks/worker.py) |
| Handler 注册 | [app/tasks/handlers/build.py](../app/tasks/handlers/build.py) |
| 并发限制 | [app/tasks/concurrency.py](../app/tasks/concurrency.py) |
| Maintenance | [app/tasks/maintenance.py](../app/tasks/maintenance.py) |
| Provider 轮询 | [app/modules/provider_tasks/poller.py](../app/modules/provider_tasks/poller.py) |
| SSE 事件服务 | [app/realtime/event_service.py](../app/realtime/event_service.py) |
| SSE Redis 唤醒 | [app/realtime/event_bus.py](../app/realtime/event_bus.py) |
| SSE 路由 | [app/realtime/sse_router.py](../app/realtime/sse_router.py) |
| LLM 客户端 | [app/ai/services/llm_client.py](../app/ai/services/llm_client.py) |
| Prompt 注册 | [app/ai/prompts/registry.py](../app/ai/prompts/registry.py) |
| Provider 接口 | [app/providers/base.py](../app/providers/base.py) |
| 自定义 HTTP | [app/providers/custom_http.py](../app/providers/custom_http.py) |
| Safe HTTP | [app/core/safe_http.py](../app/core/safe_http.py) |
| MinIO | [app/media/storage.py](../app/media/storage.py) |
| AIGC 标识 | [app/media/aigc_label_service.py](../app/media/aigc_label_service.py) |
| FFmpeg | [app/media/ffmpeg_service.py](../app/media/ffmpeg_service.py) |

