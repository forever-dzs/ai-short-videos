# 墨影后端第五阶段验收报告

验收日期：2026-11-26  
范围：任务中心、取消重试、批量操作、统一删除恢复、Maintenance、性能与全链路验收。

## 1. 模块完成情况

| 模块 | 状态 | 说明 |
|---|---|---|
| Job 列表与详情 | 完成 | 状态、类型、项目、仅失败、创建时间筛选；输入和输出摘要脱敏 |
| JobStats | 完成 | 运行/排队/待执行/等待态/今日失败/多币种模型调用成本 |
| JobAttempt | 完成 | 分页查询、前端详情展示 |
| 单任务取消 | 完成 | `CANCELLING`、ProviderTask 取消请求、Worker 协作退出、终态确认 |
| 批量取消 | 完成 | `Idempotency-Key`、逐项结果、成功项不回滚 |
| 单任务重试 | 完成 | 新 Job、`parent_job_id`、原 Job 保持 FAILED |
| 批量重试 | 完成 | 幂等、逐项结果、单项失败原因 |
| 视频重试复用 | 完成 | 新 Batch、批次链、成功片段复用、失败片段补生成、UNKNOWN 禁止重试 |
| 批量删除 | 完成 | `/resources/batch-delete`、8 类资源、逐项结果、`DeletionBatch` |
| 单资源删除 | 完成 | 单资源入口统一走 `ResourceDeletionService` |
| 删除与活动任务联动 | 完成 | 先请求取消并返回 `PENDING`，Maintenance 续办 |
| 恢复 | 完成 | 父子依赖、保留期、唯一冲突、历史引用和媒体清理校验 |
| Maintenance | 完成 | 删除续办、过期媒体标记、引用保护、Checkpoint、临时文件、SSE、幂等记录 |
| Worker 并发隔离 | 完成 | LLM/Image/Video/Media 独立 Semaphore |
| SSE 压测 | 完成 | 真实 Uvicorn + Redis，100 路连接通过 |
| 全链路 E2E | 完成 | 小说上传到视频下载、任务、成本、删除恢复 |
| 前端联调 | 完成 | Job 筛选/重试/Attempt、资源批量删除与模块恢复路径 |

## 2. 工程目录

```text
moying-server/
├── app/
│   ├── ai/
│   │   ├── pricing/
│   │   ├── prompts/
│   │   │   ├── asset/
│   │   │   ├── episode/
│   │   │   ├── novel/
│   │   │   ├── review/
│   │   │   ├── script/
│   │   │   └── storyboard/
│   │   ├── schemas/
│   │   └── services/
│   ├── api/v1/
│   ├── core/
│   ├── db/
│   │   ├── migrations/
│   │   ├── models/
│   │   └── session.py
│   ├── media/
│   ├── modules/
│   │   ├── assets/
│   │   ├── auth/
│   │   ├── costs/
│   │   ├── deletions/
│   │   ├── episodes/
│   │   ├── images/
│   │   ├── jobs/
│   │   ├── model_configs/
│   │   ├── novels/
│   │   ├── projects/
│   │   ├── provider_tasks/
│   │   ├── scripts/
│   │   ├── storyboards/
│   │   └── videos/
│   ├── providers/
│   ├── realtime/
│   ├── tasks/
│   │   └── handlers/
│   ├── utils/
│   ├── main.py
│   ├── worker_main.py
│   └── maintenance_main.py
├── tests/
│   ├── contract/
│   ├── integration/
│   └── unit/
├── scripts/
├── .env.example
├── alembic.ini
├── compose.yaml
├── Dockerfile
├── pyproject.toml
└── README.md
```

## 3. 数据库迁移

本阶段不新增表和字段。

| Revision | 说明 | 状态 |
|---|---|---|
| `0001_initial_schema` | v1.2.2 MVP 基线，含 jobs/job_attempts/provider_tasks/deletion_batches/graph_runs/media_objects/video 表 | 已通过 PostgreSQL 空库迁移；历史阶段已验证 downgrade/upgrade 往返 |

本阶段仅补充 SQLite ORM 部分唯一索引的 `sqlite_where`，用于让测试软删除语义与 PostgreSQL 部分索引一致，不改变 PostgreSQL DDL。

## 4. API 清单

```text
POST   /api/v1/auth/register
POST   /api/v1/auth/login
POST   /api/v1/auth/refresh
POST   /api/v1/auth/logout
GET    /api/v1/auth/me
GET    /api/v1/model-configs
POST   /api/v1/model-configs
GET    /api/v1/model-configs/{config_id}
PUT    /api/v1/model-configs/{config_id}
DELETE /api/v1/model-configs/{config_id}
POST   /api/v1/model-configs/{config_id}/test
POST   /api/v1/projects
GET    /api/v1/projects
GET    /api/v1/projects/{project_id}
PUT    /api/v1/projects/{project_id}
DELETE /api/v1/projects/{project_id}
POST   /api/v1/projects/{project_id}/restore
GET    /api/v1/projects/{project_id}/overview
GET    /api/v1/projects/{project_id}/costs
GET    /api/v1/projects/{project_id}/novels
POST   /api/v1/projects/{project_id}/novels/upload
GET    /api/v1/novels/{novel_id}
POST   /api/v1/novels/{novel_id}/complete-upload
POST   /api/v1/novels/{novel_id}/parse
GET    /api/v1/projects/{project_id}/scripts
POST   /api/v1/projects/{project_id}/scripts/generate
GET    /api/v1/scripts/{script_id}
PUT    /api/v1/scripts/{script_id}
DELETE /api/v1/scripts/{script_id}
POST   /api/v1/scripts/{script_id}/restore
GET    /api/v1/scripts/{script_id}/versions
POST   /api/v1/scripts/{script_id}/split-episodes
GET    /api/v1/scripts/{script_id}/episodes
GET    /api/v1/episodes/{episode_id}
PUT    /api/v1/episodes/{episode_id}
DELETE /api/v1/episodes/{episode_id}
POST   /api/v1/episodes/{episode_id}/restore
GET    /api/v1/episodes/{episode_id}/versions
GET    /api/v1/episodes/{episode_id}/shots
POST   /api/v1/episodes/{episode_id}/split-shots
GET    /api/v1/shots/{shot_id}
PUT    /api/v1/shots/{shot_id}
DELETE /api/v1/shots/{shot_id}
POST   /api/v1/shots/{shot_id}/restore
PUT    /api/v1/shots/{shot_id}/prompt
GET    /api/v1/assets
POST   /api/v1/assets
GET    /api/v1/assets/export
GET    /api/v1/assets/{asset_id}
PUT    /api/v1/assets/{asset_id}
DELETE /api/v1/assets/{asset_id}
POST   /api/v1/assets/{asset_id}/restore
GET    /api/v1/assets/{asset_id}/versions
GET    /api/v1/assets/{asset_id}/references
POST   /api/v1/assets/{asset_id}/generate-image
POST   /api/v1/episodes/{episode_id}/generate-video
GET    /api/v1/projects/{project_id}/videos
GET    /api/v1/video-batches/{batch_id}
DELETE /api/v1/video-batches/{batch_id}
POST   /api/v1/video-batches/{batch_id}/restore
GET    /api/v1/video-batches/{batch_id}/segments
POST   /api/v1/video-batches/{batch_id}/compose
GET    /api/v1/video-segments/{segment_id}
DELETE /api/v1/video-segments/{segment_id}
POST   /api/v1/video-segments/{segment_id}/restore
GET    /api/v1/videos/{video_id}
DELETE /api/v1/videos/{video_id}
POST   /api/v1/videos/{video_id}/restore
GET    /api/v1/videos/{video_id}/download
GET    /api/v1/jobs
GET    /api/v1/jobs/{job_id}
GET    /api/v1/jobs/{job_id}/attempts
GET    /api/v1/jobs/{job_id}/costs
POST   /api/v1/jobs/{job_id}/cancel
POST   /api/v1/jobs/{job_id}/retry
POST   /api/v1/jobs/batch-cancel
POST   /api/v1/jobs/batch-retry
GET    /api/v1/jobs/stats
GET    /api/v1/jobs/events
GET    /api/v1/events/stream
POST   /api/v1/resources/batch-delete
GET    /api/v1/costs
GET    /api/v1/costs/summary
GET    /api/v1/health/live
GET    /api/v1/health/ready
```

## 5. Job 类型

- `PARSE_NOVEL`
- `GENERATE_SCRIPT`
- `SCRIPT_SPLIT_EPISODES`
- `STORYBOARD_SPLIT`
- `IMAGE_GENERATION`
- `VIDEO_GENERATION_BATCH`
- `COMPOSE_EPISODE_VIDEO`

## 6. Provider 清单

- `mock`: 隔离的测试/开发 Provider，支持 LLM、图片和视频。
- `openai-compatible`: 支持 LLM；不伪装图片或视频能力。

图片和视频业务均只依赖 Provider Adapter，不直接调用供应商 SDK。

## 7. Prompt 清单

- `novel.parse_system`
- `script.story_analysis`
- `script.script_writer`
- `script.script_review`
- `episode.episode_split`
- `storyboard.storyboard_plan`
- `storyboard.storyboard_writer`
- `storyboard.storyboard_review`
- `asset.asset_extract`
- `review.content_moderation`
- `review.prompt_injection_check`

## 8. 环境变量

完整字段见 `.env.example`。第五阶段新增：

```text
CHECKPOINT_RETENTION_DAYS=30
TEMP_FILE_RETENTION_HOURS=24
MAINTENANCE_BATCH_SIZE=100
```

关键运行配置：

```text
DATABASE_URL
REDIS_URL
MINIO_ENDPOINT
MINIO_ACCESS_KEY
MINIO_SECRET_KEY
MINIO_BUCKET
JOB_LEASE_SECONDS
JOB_LEASE_RENEW_SECONDS
JOB_DISPATCH_SCAN_SECONDS
WORKER_MAX_JOBS
LLM_CONCURRENCY
IMAGE_CONCURRENCY
VIDEO_CONCURRENCY
MEDIA_CONCURRENCY
PROVIDER_POLL_INTERVAL_SECONDS
PROVIDER_UNKNOWN_RECONCILE_SECONDS
SSE_HEARTBEAT_SECONDS
SSE_MAX_CONNECTION_SECONDS
SSE_EVENT_RETENTION_DAYS
IDEMPOTENCY_RETENTION_HOURS
```

## 9. 部署与启动

```powershell
docker compose up -d postgres redis minio
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000
.\.venv\Scripts\python.exe -m app.worker_main
.\.venv\Scripts\python.exe -m app.maintenance_main
```

前端：

```powershell
npm --prefix ..\moying-web run dev
```

## 10. 单元测试报告

- Ruff check：通过。
- Ruff format：通过。
- Pytest：`75 passed`。
- 最大后端 Python 文件：`487` 行，无文件超过 500 行。
- 覆盖：ProviderTask UNKNOWN、不盲目重提、AIGC 派生/失败/重试、FFmpeg、媒体引用、Worker Semaphore、Checkpoint、临时文件、恢复冲突。

## 11. 集成测试报告

- 批量 Job 取消/重试幂等和部分成功：通过。
- 视频多代重试、新 Batch、成功片段复用、UNKNOWN 拒绝：通过。
- 项目级 PENDING 删除与 Maintenance 续办：通过。
- Asset 引用确认和恢复：通过。
- 唯一索引恢复冲突：通过。
- 事件补偿用户隔离和游标：通过。
- 多币种 JobStats：通过。

## 12. E2E 测试报告

`tests/integration/test_stage5_e2e.py` 已通过：

上传小说 -> 完整上传 -> 解析 -> 剧本生成 -> 拆集 -> 分镜/资产 -> 图片生成 -> 视频生成 -> ProviderTask 对账 -> 整集合成 -> AIGC -> 下载 -> Job/成本 -> 项目删除 -> 恢复。

## 13. SSE 压测报告

- 环境：真实 Uvicorn、真实 Redis、SQLite 测试库、100 个独立 HTTP SSE 连接。
- 命令：`scripts.load_sse`。
- 结果：`sse_load=ok connections=100 hold_seconds=3.0`。
- 结论：达到文档初始容量 100 连接目标，不代表生产 SLA。

## 14. Worker 并发测试报告

- LLM 配置并发 `2`，投放 8 个模拟 Job。
- 实测最大同时执行数：`2`。
- 图片、视频、媒体合成使用独立 Semaphore，避免跨资源饥饿。

## 15. 已知问题和技术债

- 文档未冻结生产图片/视频供应商协议，当前媒体 Provider 只有隔离 Mock；接入生产供应商需新增 Adapter。
- 字幕烧录仍未启用，请求会明确失败；外部音轨混流已实现。
- Job 耗时未增加冻结 DTO 字段，前端由 `started_at`、`finished_at` 计算。
- 文档没有 Checkpoint 独立表，Maintenance 只清理 `graph_runs.checkpoint_ref`。
- SSE 100 连接压测使用 SQLite 测试库验证连接与 Redis 唤醒；生产 PostgreSQL 环境仍需结合目标部署继续压测。
- 前端 Vite 仍有主 chunk 超过 500 KB 警告，不影响功能验收。
- `BatchJobOperationResult` 在文档中没有字段表，当前沿用显式逐项 `job_id/success/job/error_code/message`。

## 16. 最终验收结论

第五阶段全部关键验收项通过。没有未完成的阻塞性后端功能，可以宣布项目后端第一至第五阶段开发完成。
