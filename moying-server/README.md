# 墨影后端

墨影 AI 小说转短视频平台的模块化单体后端。API、Worker、Maintenance 共用业务代码与数据库模型。

## 本地启动

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -e ".[dev]"
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

Windows PowerShell 激活虚拟环境后可直接使用 `python`、`alembic` 与 `uvicorn`。

```powershell
docker compose up -d postgres redis minio
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
.\.venv\Scripts\python.exe -m app.worker_main
.\.venv\Scripts\python.exe -m app.maintenance_main
```

## 测试

```powershell
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m ruff check app tests scripts
.\.venv\Scripts\python.exe -m ruff format --check app tests scripts
```

PostgreSQL 迁移集成测试需要设置 `TEST_DATABASE_URL`。Redis、MinIO 集成测试需要对应本地服务；单元测试默认使用 Mock Adapter 与假客户端，不依赖外部服务。

MinIO 冒烟使用 Compose 内网地址 `minio:9000`：

```powershell
docker run --rm --network moying-server_default -e APP_ENV=test -e DEBUG=false -e MINIO_ENDPOINT=minio:9000 -e MINIO_ACCESS_KEY=minio -e MINIO_SECRET_KEY=replace_me -e MINIO_SECURE=false moying-server:stage1 python -m scripts.smoke_storage
```

第二阶段 Prompt 位于 `app/ai/prompts/`，覆盖小说分析、剧本写作、剧本审查和剧集拆分；Worker 注册 `PARSE_NOVEL`、`GENERATE_SCRIPT`、`SCRIPT_SPLIT_EPISODES`。

模型供应商未返回费用时，可通过 `MODEL_PRICE_CATALOG_PATH` 指向版本化价格目录。规则按 `provider + model_pattern` 匹配，并使用 `input_price_per_million`、`output_price_per_million`、`currency` 和 `price_version` 生成 `ESTIMATED` 成本；无匹配规则时不伪造金额。

前端默认使用 Vite `/api` 代理到 `http://localhost:8000`。Project、Novel、Script、Episode、Cost 的 TypeScript DTO 已与第二阶段真实 API 同步，小说解析使用异步 Job 轮询。

第三阶段新增 Storyboard、Asset、AssetVersion 和 ShotAssetRelation 路由，Worker 注册 `STORYBOARD_SPLIT`。Prompt 增加 Storyboard Planner、Writer、Reviewer、Asset Extractor、内容审核和 Prompt Injection 检测。单元/集成测试不依赖外部图片或视频生成。

## 第四阶段媒体生产

第四阶段新增图片/视频 Provider Adapter、ProviderTask Poller/Reconciler、
视频批次与片段、FFmpeg 整集合成、EpisodeVideo 视频库、AIGC 派生媒体和媒体引用保护。
生产镜像已安装 `ffmpeg` 与 `ffprobe`：

```powershell
docker build -t moying-server:stage4 .
docker run --rm moying-server:stage4 sh -c "ffmpeg -version | head -n 1; ffprobe -version | head -n 1"
docker run --rm -v ${PWD}:/app -w /app moying-server:stage4 python -m scripts.smoke_ffmpeg
```

阶段四专项回归：

```powershell
.\.venv\Scripts\python.exe -m pytest tests/unit/test_stage4_media.py `
  tests/unit/test_storage_and_aigc.py tests/integration/test_video_api.py
npm --prefix ..\moying-web run build
npm --prefix ..\moying-web run lint
```

## 第五阶段任务中心与运维

第五阶段补齐任务筛选、批量取消/重试、视频重试批次复用、统一批量删除、
删除 PENDING 续办、恢复冲突、媒体/Checkpoint/临时文件清理和 Worker 并发隔离。

SSE 初始容量压测（100 连接）：

```powershell
$env:API_BASE_URL="http://127.0.0.1:8000/api/v1"
$env:SSE_CONNECTIONS="100"
$env:SSE_HOLD_SECONDS="3"
.\.venv\Scripts\python.exe -m scripts.load_sse
```

真实 FFmpeg 合成冒烟：

```powershell
docker run --rm -v ${PWD}:/app -w /app moying-server:stage4 python -m scripts.smoke_ffmpeg
```

