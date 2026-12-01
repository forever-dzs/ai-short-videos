# 墨影前端架构设计文档

> 适用项目：`moying-web`
>
> 文档目标：让第一次接触本项目的开发人员理解页面、路由、状态、API、Job、SSE、MinIO 直传和完整业务流程。
>
> 代码基线日期：2026-12-01

## 1. 这份文档解决什么问题

前端不是简单地把接口数据显示到页面上。它在整个系统中还负责：

1. 维护登录态，并在 Access Token 过期时自动续期。
2. 调用后端 API 创建异步 Job。
3. 通过 SSE 接收 Job 状态变化，同时保留 REST 轮询兜底。
4. 在 Job 进入终态后刷新项目、剧本、分镜、资产、视频等缓存。
5. 通过 MinIO 预签名 URL 直传小说和图片，避免文件流经过业务 API。
6. 处理编辑版本冲突、本地草稿、长短任务恢复和批量操作。

理解这份文档后，应该能回答：

- 页面数据从哪里来？
- 为什么创建任务后接口只返回 `job_id`？
- SSE 断线后页面为什么还能更新？
- 上传文件为什么没有经过 FastAPI？
- 哪些状态应该放 React Query，哪些放 Zustand？
- 用户从新建项目到拿到整集视频，前端依次做了什么？

## 2. 技术栈

| 领域 | 技术 | 用途 |
| --- | --- | --- |
| UI 框架 | React 18 | 页面和组件 |
| 语言 | TypeScript | 静态类型 |
| 构建工具 | Vite 5 | 开发服务器、生产构建、代理 |
| 路由 | React Router 6 | 路由、受保护页面、懒加载 |
| UI 组件 | Ant Design 5 | 表格、表单、弹窗、布局等 |
| 服务端状态 | TanStack React Query 5 | 请求缓存、失效、轮询、Mutation |
| 客户端状态 | Zustand 5 | 侧栏、SSE 连接状态、生成偏好、批量选择 |
| HTTP | Axios | 统一请求、拦截器、Token 刷新 |
| Markdown | react-markdown + remark-gfm + rehype-sanitize | 剧本和分镜 Markdown |
| Mock | MSW | 浏览器 Service Worker 模拟后端 |
| 测试 | Vitest + Testing Library + jsdom | 单元和组件测试 |

入口和依赖见：

- [package.json](../package.json)
- [src/main.tsx](../src/main.tsx)
- [src/app.tsx](../src/app.tsx)
- [vite.config.ts](../vite.config.ts)

## 3. 总体架构

```mermaid
flowchart LR
  Browser[浏览器]
  React[React 页面与组件]
  Router[React Router]
  Query[React Query]
  Store[Zustand]
  HTTP[Axios HTTP 层]
  SSE[自定义 SSE EventBus]
  API[FastAPI /api/v1]
  MinIO[MinIO 预签名 URL]
  Local[localStorage / sessionStorage]

  Browser --> React
  React --> Router
  React --> Query
  React --> Store
  Query --> HTTP
  React --> SSE
  HTTP --> API
  SSE --> API
  Browser --> Local
  HTTP -->|申请预签名地址| API
  Browser -->|PUT 文件| MinIO
  Browser -->|GET 预览或下载| MinIO
```

关键原则：

- **PostgreSQL 是后端业务事实源**，前端不能把浏览器缓存当作最终状态。
- **React Query 是前端服务端状态缓存**，收到 SSE 或轮询结果后更新或失效。
- **Zustand 只放客户端 UI 状态**，不保存 Job、项目、剧本等权威业务数据。
- **Access Token 只保存在内存变量中**，刷新页面后通过 HttpOnly Refresh Cookie 恢复会话。
- **MinIO 文件不经过普通 JSON 请求封装**，浏览器使用预签名 URL 直传直取。

## 4. 本地启动

### 4.1 连接真实后端

```powershell
npm install
npm run dev
```

默认地址：

- 前端：`http://localhost:5173`
- Vite 代理：`/api` -> `http://localhost:8000`

代理配置位于 [vite.config.ts](../vite.config.ts)。

### 4.2 使用 MSW Mock

```powershell
$env:VITE_USE_MOCK="true"
npm run dev
```

关闭 Mock 并清理 Service Worker：

```powershell
Remove-Item Env:VITE_USE_MOCK -ErrorAction SilentlyContinue
npm run dev
```

首次加载时 [src/main.tsx](../src/main.tsx) 会根据 `VITE_USE_MOCK` 决定启动 MSW，或在真实模式下注销残留的 `mockServiceWorker.js`。

### 4.3 常用命令

```powershell
npm run dev
npm run build
npm run lint
npm run test
npm run test:watch
npm run preview
```

## 5. 目录结构与职责

```text
src/
  api/               按业务模块封装 REST API
  components/        可复用组件：布局、Job、Markdown、批量、媒体等
  events/            SSE 连接、事件分发、事件类型
  hooks/             Job 监听、轮询、选择、草稿、防抖等 Hook
  http/              Axios、Token、错误归一化、MinIO 上传下载
  interface/         API DTO 与枚举类型
  mock/              MSW Handler 和内存数据库
  pages/             路由页面和页面级组件
  stores/            Zustand 客户端状态
  types/             全局和 Vite 环境类型
  utils/             格式化、错误文案、存储、下载等纯函数
  app.tsx            Provider 和全局主题装配
  main.tsx           浏览器启动入口
  router.tsx         路由表、登录保护、懒加载
```

### 5.1 分层调用约定

推荐依赖方向：

```text
页面 / 组件
  -> Hook
  -> api
  -> http
  -> 后端
```

页面可以直接调用 `api`，但不要在多个页面重复写 Axios 细节。所有请求最终都经过 [src/http/index.ts](../src/http/index.ts)。

## 6. 应用启动过程

启动顺序如下：

1. [src/main.tsx](../src/main.tsx) 判断是否启用 Mock。
2. 真实模式检查并注销遗留的 MSW Service Worker。
3. 创建 React 根节点。
4. [src/app.tsx](../src/app.tsx) 装配 Ant Design、React Query、Router。
5. [src/router.tsx](../src/router.tsx) 进入受保护路由。
6. `ProtectedRoute` 请求 `/auth/me`，确认当前用户。
7. `AppLayout` 加载用户偏好和全局 Job 事件监听。
8. 页面按路由懒加载。

React Query 全局默认值：

- 查询失败重试 1 次。
- 窗口重新聚焦时不自动刷新。
- 默认缓存新鲜时间 15 秒。
- Mutation 默认不重试。

这些默认值适合后台工作台场景，避免频繁切窗导致大量请求。

## 7. 路由与权限

路由定义在 [src/router.tsx](../src/router.tsx)。

| 路由 | 页面 | 主要功能 |
| --- | --- | --- |
| `/login` | 登录 | 手机号密码登录和注册 |
| `/projects` | 项目列表 | 项目进度、成本和入口 |
| `/projects/new` | 新建项目/创建流程 | 上传小说、解析、生成剧本 |
| `/projects/:projectId/scripts/:scriptId` | 剧本 | 编辑、冲突处理、拆集 |
| `/projects/:projectId/scripts/:scriptId/episodes` | 剧集列表 | 剧集进度和后续入口 |
| `/episodes/:episodeId` | 单集编辑 | 编辑剧集正文、生成分镜 |
| `/episodes/:episodeId/storyboard` | 分镜 | 镜头、资产、图片、视频 |
| `/assets` | 资产库 | 角色、场景、道具与图片 |
| `/videos` | 视频库 | 片段、整集视频、合成 |
| `/jobs` | 任务中心 | 状态、取消、重试、批量操作 |
| `/prompts` | 提示词管理 | 用户可管理的 Prompt |
| `/recycle-bin` | 回收站 | 软删除资源恢复 |
| `/settings` | 设置 | 模型配置、偏好 |

登录保护逻辑：

- `ProtectedRoute` 使用 React Query 请求 `getMe()`。
- 未登录或用户请求失败时跳转 `/login`。
- `moying:auth-expired` 是全局登录失效事件。
- Access Token 过期时，HTTP 层先尝试 Refresh；Refresh 失败才广播登录失效。
- 页面使用 `React.lazy` 拆包，降低首屏体积。

## 8. HTTP 层

核心文件：

- [src/http/index.ts](../src/http/index.ts)
- [src/http/token.ts](../src/http/token.ts)
- [src/http/errorHandler.ts](../src/http/errorHandler.ts)

### 8.1 API Base URL

```ts
const baseURL = import.meta.env.VITE_API_BASE_URL ?? "/api/v1";
```

开发环境默认使用 Vite 代理。生产环境可以由部署平台配置 `VITE_API_BASE_URL`。

### 8.2 统一响应信封

后端成功响应结构：

```json
{
  "code": 200,
  "message": "成功",
  "data": {}
}
```

`request<T>()` 会取出 `data`，所以页面层拿到的直接是业务 DTO。分页结构通常为：

```json
{
  "items": [],
  "total": 0,
  "page": 1,
  "page_size": 20
}
```

### 8.3 Access Token 与 Refresh Token

- Access Token 是短时 JWT，只放在 JavaScript 内存变量中。
- Refresh Token 由后端写入 HttpOnly Cookie，前端 JavaScript 无法读取。
- 每个普通请求由请求拦截器自动加入 `Authorization: Bearer <token>`。
- 遇到 401 时，响应拦截器只发起一个共享 Refresh Promise，避免并发请求重复刷新。
- 登录、注册、刷新、登出接口本身不参与自动 Refresh，防止循环。
- Refresh 成功后会重放原请求。
- Refresh 失败会清空 Token 并跳转登录页。

刷新页面后，内存中的 Access Token 会丢失。页面重新请求 `/auth/me`，若返回 401，HTTP 层使用 Cookie 刷新，随后重试。

### 8.4 业务错误

错误数据会被归一化为：

```ts
interface ApiError {
  code: string;
  message: string;
  retryable: boolean;
  details?: Record<string, unknown>;
  trace_id?: string;
  status?: number;
  retry_after?: number;
}
```

全局错误处理会：

- 对同一错误 3 秒内只弹一次，避免多个并发请求重复提示。
- 跳过登录失效、404、版本冲突、任务冲突、请求取消等由页面自行处理的错误。
- 展示服务端 `trace_id`，方便排查。
- 对 429 显示 `Retry-After` 建议。

### 8.5 幂等键

创建项目、生成剧本、生成分镜、生成图片、生成视频、重试和批量操作等写接口要求：

```http
Idempotency-Key: <uuid>
```

前端通过 `createIdempotencyKey()` 生成。用户重复点击或网络重试时，相同请求标识可以避免后端重复创建业务记录。

注意：它不是防重复点击 UI 锁，也不能替代后端并发控制。页面中的 `useParamLock` 只是本地交互保护。

### 8.6 MinIO 预签名上传

小说和资产图片采用四步上传：

1. 前端调用业务 API 申请上传票据。
2. 后端创建 `MediaObject` 并返回 MinIO 预签名 PUT URL。
3. 前端通过 `uploadToPresignedUrl()` 直接把文件上传到 MinIO。
4. 前端调用 `complete-upload`，后端检查对象大小、MIME、内容和校验和。

预签名上传：

- 不携带业务 Access Token。
- 不解析统一 JSON 信封。
- 使用独立 Axios 请求。
- 支持上传进度回调。

相关实现：

- [src/api/novel/index.ts](../src/api/novel/index.ts)
- [src/api/asset/index.ts](../src/api/asset/index.ts)
- [src/http/index.ts](../src/http/index.ts)

下载或预览同样由后端签发短期 URL，前端不永久保存 MinIO 凭证。

## 9. 状态管理

### 9.1 React Query：服务端状态

适用于：

- 项目、剧本、剧集、分镜、资产、视频、任务列表。
- 当前 Job 详情。
- 用户信息和偏好。
- 模型配置和提示词模板。

常用模式：

- `useQuery` 拉取并缓存。
- `useMutation` 执行写操作。
- `invalidateQueries` 在写操作或 Job 终态后刷新相关数据。
- `setQueryData` 在 SSE 到达时局部更新 Job。
- `refetchInterval` 实现 REST 轮询。

### 9.2 Zustand：客户端状态

[src/stores/appStore.ts](../src/stores/appStore.ts) 保存：

- 侧栏折叠状态。
- SSE 连接状态。
- 用户生成偏好。

[src/stores/selectionStore.ts](../src/stores/selectionStore.ts) 保存：

- 是否进入批量选择模式。
- 当前资源类型。
- 已选 ID。

这些状态不需要服务端确认，所以不适合放进 React Query。

### 9.3 浏览器存储

`localStorage`：

- 剧本、剧集、镜头 Prompt 草稿。
- 部分 UI 提示标记。
- Mock 登录标记。

`sessionStorage`：

- 新建项目流程恢复信息，例如 `projectId`、`novelId`、解析 Job ID、剧本 Job ID。

典型键：

```text
moying:draft:script:<scriptId>:<baseVersion>
moying:draft:episode:<episodeId>:<baseVersion>
moying:draft:shot-prompt:<shotId>:<version>
moying:project-create-session
```

草稿不是业务事实源。提交时仍必须携带服务端 `base_version`，否则进入版本冲突处理。

## 10. 页面和业务能力

### 10.1 登录页

功能：

- 登录和注册切换。
- 登录成功后保存 Access Token。
- 根据跳转前地址返回原页面。
- 登录状态过期提示。

### 10.2 项目列表

显示：

- 小说名、集数、分镜完成度、视频完成度。
- 成本汇总。
- 项目整体进度。

入口跳转由 [src/pages/project/flowNavigation.ts](../src/pages/project/flowNavigation.ts) 决定：

- 没有剧本 -> 创建流程。
- 剧本未完成 -> 创建流程恢复。
- 有拆集任务 -> 剧本页。
- 有剧集 -> 剧集列表。
- 否则 -> 剧本页。

### 10.3 新建项目与自动生成流程

核心文件：[src/pages/projectCreate/index.tsx](../src/pages/projectCreate/index.tsx)

用户操作链：

1. 创建项目。
2. 初始化小说上传。
3. 直传 MinIO。
4. 完成上传校验。
5. 创建 `PARSE_NOVEL` Job。
6. 等待解析成功。
7. 创建 `GENERATE_SCRIPT` Job。
8. 等待剧本生成。
9. 进入剧本编辑页。

前端使用 `useActiveWorkflowJob` 监听 Job：

- 通过 SSE/轮询获得状态。
- 成功时刷新小说或剧本。
- 失败或取消时停止流程并提示。
- 刷新页面后通过 `sessionStorage` 和活动 Job 查询恢复流程。

### 10.4 剧本页

功能：

- 显示剧本 Markdown。
- 加载版本号和最近版本。
- 自动保存本地草稿。
- 显式保存时执行版本冲突检查。
- 创建 `SCRIPT_SPLIT_EPISODES` Job。
- 如果下游已有分镜，重新拆集必须确认清理。

版本冲突时：

- 后端返回 `VERSION_CONFLICT` 和最新服务端内容。
- 页面展示“我的草稿”和“服务端最新版本”。
- 用户可选择采用服务端版本，或用最新版本号重新提交草稿。
- 不会静默覆盖。

### 10.5 剧集列表和单集编辑

剧集列表：

- 显示分镜数量和视频进度。
- 如果有活动任务，限制会冲突的编辑操作。
- 点击后根据是否已有分镜进入单集编辑或分镜页。

单集编辑：

- 编辑剧集 Markdown 和标题。
- 保存时检查 `base_version`。
- 创建 `STORYBOARD_SPLIT` Job。
- 任务成功后刷新剧集、分镜、资产和视频缓存。

### 10.6 分镜页

核心文件：[src/pages/storyboard/index.tsx](../src/pages/storyboard/index.tsx)

功能：

- 镜头卡片展示场景、台词、运镜、时长和资产引用。
- 编辑镜头 Prompt 和参考资产。
- 触发资产图片生成 `IMAGE_GENERATION`。
- 触发视频批次 `VIDEO_GENERATION_BATCH`。
- 查看活动 Job 进度。
- 跳转资产库或视频库。

Prompt 参考资产生成规则由前后端共同约束，后端仍是最终校验方。

### 10.7 资产库

功能：

- 角色、场景、道具分类。
- 上传设定图。
- 调用图片模型生成新版本。
- 查看版本历史、引用关系、AIGC 标识状态。
- 删除前检查引用。
- 导出 CSV。

图片生成也是异步 Job。接口返回 `job_id` 后，页面通过 Job 监听刷新资产。

### 10.8 视频库

视频层级：

```text
项目
  -> 剧集
    -> 视频生成批次
      -> 视频片段
    -> 整集视频
```

功能：

- 按项目、剧本、剧集、镜头筛选。
- 查看片段和整集视频。
- 创建整集视频生成 Job。
- 选择片段执行 FFmpeg 合成 Job。
- 请求短期下载 URL。

### 10.9 任务中心

任务中心定位：

- 所有 Job 的统一可观测入口。
- 支持按状态、类型、项目、时间筛选。
- 支持单条/批量取消和重试。
- 显示执行尝试、Worker、阶段、错误码和输入/输出快照。

取消是协作式取消：

- 后端先进入 `CANCELLING`。
- Worker 在安全检查点退出。
- 外部供应商任务需要进入取消/对账流程。
- 前端不能假设点击后立刻变成 `CANCELLED`。

重试通常会创建一个带 `parent_job_id` 的新 Job，而不是直接重置原 Job。

### 10.10 提示词、设置和回收站

- 提示词页管理用户可自定义的 Prompt。
- 设置页管理 LLM、图片、视频模型配置和测试。
- 回收站展示软删除资源，并处理恢复冲突。

## 11. Job 在前端的概念

Job 表示一个耗时业务任务。前端不执行任务，只负责：

1. 请求创建 Job。
2. 接收 `job_id` 和初始状态。
3. 监听状态、阶段和进度。
4. 进入终态后刷新业务数据。

常见状态：

| 状态 | 含义 | 前端行为 |
| --- | --- | --- |
| `PENDING` | 已创建，尚未投递 | 显示等待，继续监听 |
| `QUEUED` | 已进入 Arq 队列 | 显示排队 |
| `RUNNING` | Worker 正在执行 | 显示阶段和进度 |
| `WAITING_PROVIDER` | 等待外部模型/媒体供应商 | Worker 已释放租约，页面继续等待 |
| `WAITING_REVIEW` | 预留的人工/外部审核等待状态 | 当前主流程很少进入 |
| `CANCELLING` | 已请求取消 | 等待 Worker 或 Maintenance 确认 |
| `SUCCEEDED` | 成功 | 刷新业务数据 |
| `FAILED` | 失败 | 展示错误码和是否可重试 |
| `CANCELLED` | 已取消 | 停止轮询 |

终态集合：

```ts
["SUCCEEDED", "FAILED", "CANCELLED"]
```

### 11.1 前端、Job、Worker 和 Agent 的关系

- 前端创建 Job、展示 Job、消费 SSE、执行 REST 轮询兜底。
- Worker 是后端的独立进程，负责真正执行 Job。
- 浏览器不执行模型任务，也不持有 Arq 队列连接。
- 当前后端没有自主 Agent 或 LangGraph 执行图；模型调用由固定 Pipeline 编排。
- 前端“生成偏好”“提示词管理”只是配置输入，不能替代后端任务状态。

因此，前端看到 `RUNNING`、`WAITING_PROVIDER`、`SUCCEEDED` 时，必须以 API 返回值为准，不能根据页面本地计时器自行判断任务完成。

## 12. SSE 详细设计

SSE 是 Server-Sent Events。服务端保持一个 HTTP 长连接，在状态变化时主动向浏览器推送文本事件。

本项目没有直接使用浏览器原生 `EventSource`，原因是原生 `EventSource` 不能自定义 `Authorization` 请求头。前端使用 `fetch()` 建立流式请求，再自行解析 SSE 格式。

### 12.1 SSE 解决什么问题

没有 SSE 时，页面只能定时请求：

```text
每 5 秒请求 /jobs/{id}
```

任务多、用户多时会产生大量无意义请求。SSE 可以：

- Job 状态变化后立即推送。
- 减少正常情况下的请求延迟。
- 让多个页面共享同一条全局事件连接。

SSE 不是唯一可靠性机制。轮询和补偿接口仍然保留。

### 12.2 前端连接入口

服务端路径：

```text
GET /api/v1/events/stream
```

请求头：

```http
Accept: text/event-stream
Authorization: Bearer <access-token>
Last-Event-ID: <last-event-id>
```

代码位于 [src/events/eventBus.ts](../src/events/eventBus.ts)。

### 12.3 SSE 文本格式

服务端发送：

```text
id: 123
event: job.progress
data: {"job_id":"...","status":"RUNNING","progress":45,"stage":"模型生成中"}

```

前端按两个换行 `\n\n` 切分事件块，解析：

- `id`
- `event`
- `data`

非法事件会被忽略，下一轮 REST 快照仍是权威来源。

### 12.4 前端事件总线结构

`eventBus` 是单例：

- `start()` 建立连接。
- `stop()` 中止连接并清理重连定时器。
- `subscribe(jobId, callback)` 监听指定 Job。
- `subscribeAll(callback)` 监听所有用户事件。
- `lastEventId` 保存最后推进到的服务端事件 ID。
- `seenEvents` 保存最近 300 个事件 ID，避免重复处理。

`AppLayout` 挂载时调用 `useGlobalJobEvents()`：

1. 启动 EventBus。
2. 所有事件先更新已知 Job 的 Query 缓存。
3. 终态事件触发相关页面数据失效。
4. 页面卸载时停止 EventBus。

具体实现：

- [src/hooks/job/useGlobalJobEvents.ts](../src/hooks/job/useGlobalJobEvents.ts)
- [src/hooks/job/useJobWatcher.ts](../src/hooks/job/useJobWatcher.ts)
- [src/hooks/job/useActiveWorkflowJobs.ts](../src/hooks/job/useActiveWorkflowJobs.ts)

### 12.5 断线重连

连接失败后：

- 连接状态改为 `fallback`。
- 使用指数退避重连。
- 延迟从约 1 秒增长，最大 30 秒。
- SSE 页面顶部显示“实时连接不可用，正在使用 REST 轮询”提示。

连接成功后状态为 `connected`。

服务端单条 SSE 连接默认最长 30 分钟。前端在约 28 分钟时主动重建连接，避免被服务端边界直接断开。

### 12.6 事件补偿

客户端重连时如果已有 `lastEventId`，会先调用：

```text
GET /api/v1/jobs/events?after_id=<lastEventId>
```

补偿拉取 PostgreSQL 中尚未处理的事件。这样可以覆盖短时断线期间漏掉的推送。

如果服务端返回 `EVENT_CURSOR_EXPIRED`：

1. 前端清空本地事件游标和去重集合。
2. 广播 `moying:event-cursor-expired`。
3. React Query 失效 Job 列表和详情。
4. 页面通过 REST 快照重新对齐。

### 12.7 REST 轮询兜底

即使 SSE 正常，活动 Job 仍使用轮询作为安全网：

- `useJobWatcher` 对活动 Job 每 5 秒拉取一次详情。
- SSE 到达时直接更新 Query 缓存，通常先于下一次轮询。
- Job 进入终态后停止 5 秒轮询。
- 任务中心列表和统计每 8 秒刷新一次。

这形成三层机制：

```text
SSE 推送（低延迟）
  + 事件补偿（断线后追平）
  + REST 轮询（最终兜底）
```

### 12.8 终态后的缓存失效

收到 `SUCCEEDED`、`FAILED` 或 `CANCELLED` 后，前端会按需失效：

- `projects`
- `project`
- `shots`
- `assets`
- `videos`
- `episodes`

业务页面自己的 `onTerminal` 还会刷新：

- 剧本和剧集。
- 分镜和资产版本。
- 视频批次。
- 替换历史。

### 12.9 当前实现注意事项

- 后端有 `job.waiting_provider` 事件类型，但前端 `KNOWN_JOB_EVENTS` 当前未显式列出它。事件仍会按 Job 字段更新缓存，同时触发一次未知事件的用户信息刷新兜底。
- SSE 推送只负责“通知和状态缓存更新”，不能替代领域数据 REST 请求。
- Mock 模式下 MSW 会模拟 SSE 流，但仍在浏览器内定时推进 Job。

## 13. 完整前端业务流

```mermaid
sequenceDiagram
  participant U as 用户
  participant FE as 前端
  participant API as FastAPI
  participant SSE as SSE

  U->>FE: 新建项目并上传小说
  FE->>API: 创建项目
  FE->>API: 申请 MinIO 上传票据
  FE-->>FE: 直传 MinIO
  FE->>API: complete-upload
  FE->>API: 创建 PARSE_NOVEL Job
  API-->>FE: 202 + job_id
  API-->>SSE: job.created / queued / started / progress
  SSE-->>FE: 推送状态
  FE->>API: 轮询 Job 详情兜底
  API-->>SSE: job.succeeded
  FE->>API: 获取解析后小说
  FE->>API: 创建 GENERATE_SCRIPT Job
  API-->>FE: 202 + job_id
  FE->>API: 获取剧本
  FE->>API: 创建 SCRIPT_SPLIT_EPISODES Job
  FE->>API: 获取剧集
  FE->>API: 创建 STORYBOARD_SPLIT Job
  FE->>API: 生成资产图片 / 视频片段 / 整集合成
```

前端每一步都遵循同一模式：

```text
Mutation 创建 Job
  -> 保存 job_id
  -> SSE 更新缓存
  -> REST 轮询兜底
  -> 终态后请求最终业务快照
```

## 14. Mock 模式

Mock 入口：[src/mock/index.ts](../src/mock/index.ts)

MSW 提供：

- 登录和会话。
- 项目、小说、剧本、剧集、分镜、资产、视频。
- Job 状态推进。
- SSE 模拟流。
- 幂等键模拟。
- 版本冲突模拟。

Mock 数据位于 [src/mock/data/db.ts](../src/mock/data/db.ts)。

Mock Job 的推进位于 [src/mock/data/runtime.ts](../src/mock/data/runtime.ts)：

- `PENDING -> QUEUED -> RUNNING -> SUCCEEDED`
- 取消请求数轮后进入 `CANCELLED`
- 图片或视频任务成功后同步更新 Mock 业务数据

Mock 适合页面开发，但不能代表真实 Worker、Provider Poller、PostgreSQL 锁和 MinIO 行为。

## 15. 错误、加载和空状态

通用组件：

- `AsyncState` 统一 loading/error/empty。
- `FeedbackBridge` 把 HTTP 层错误弹窗绑定到 Ant Design App 上下文。
- `VersionConflictModal` 处理编辑版本冲突。
- Job 组件展示进度、等待原因、错误码和重试能力。

设计原则：

- 404、401、版本冲突等页面可自行处理的错误不弹全局框。
- 长任务创建成功后立即显示“已受理”，不把 HTTP 请求一直挂到任务完成。
- 真实最终状态总是重新请求后端 DTO，而不是根据 SSE 碎片自行拼出完整业务数据。

## 16. 测试与质量

Vitest 配置：

- [vitest.config.ts](../vitest.config.ts)
- [src/utils/testSetup.ts](../src/utils/testSetup.ts)

已覆盖重点：

- HTTP Token 刷新和错误处理。
- Job 轮询和 SSE 缓存更新辅助函数。
- Job 反馈文案。
- 版本冲突解析。
- 批量选择规则。
- 上传、分镜、视频选择和页面关键组件。

建议开发流程：

```powershell
npm run lint
npm run test
npm run build
```

## 17. 新开发人员常见任务

### 17.1 新增一个 API

1. 在 `src/interface/` 增加 DTO。
2. 在 `src/api/<module>/index.ts` 封装函数。
3. 页面或 Hook 使用 `useQuery/useMutation`。
4. 写请求时确认是否需要 `Idempotency-Key`。
5. 写操作成功后明确失效哪些 Query Key。

### 17.2 新增一个异步 Job 页面流程

1. 调用创建接口获取 `job_id`。
2. 使用 `useJobWatcher` 或 `useActiveWorkflowJob`。
3. 监听 `onTerminal`。
4. 仅在后端实际落库后刷新业务数据。
5. 处理失败、取消、重试和页面刷新恢复。

### 17.3 新增 SSE 事件消费

1. 确认后端已写入 `sse_events`。
2. 在前端 `KNOWN_JOB_EVENTS` 增加事件名。
3. 在 `useGlobalJobEvents` 决定局部更新还是失效 Query。
4. 在对应业务 Hook 中处理终态刷新。
5. 保留 REST 快照兜底。

### 17.4 排查任务一直不更新

按顺序检查：

1. Network 中 Job 创建接口是否返回 202 和 `job_id`。
2. `/api/v1/jobs/{id}` 是否持续返回状态。
3. `/api/v1/events/stream` 是否建立成功。
4. SSE 断开后是否进入 5 秒轮询。
5. 后端 Worker 和 Maintenance 是否都在运行。
6. 终态事件后业务 Query 是否失效。

## 18. 当前边界

- 前端没有直接连接 Redis 或 PostgreSQL。
- 前端不能直接判断任务成功，只展示服务端状态。
- SSE 不是业务数据存储，丢失业务快照时必须重新请求 REST。
- 前端 `workflow` 命名指业务任务链，不是 LangGraph。
- 当前没有前端自主 Agent 调度器。
- 视频合成前端只能发起请求，实际 FFmpeg 执行在后端 Worker。

## 19. 关键文件索引

| 关注点 | 文件 |
| --- | --- |
| 启动 | [src/main.tsx](../src/main.tsx) |
| Provider | [src/app.tsx](../src/app.tsx) |
| 路由 | [src/router.tsx](../src/router.tsx) |
| HTTP | [src/http/index.ts](../src/http/index.ts) |
| Token | [src/http/token.ts](../src/http/token.ts) |
| 错误 | [src/http/errorHandler.ts](../src/http/errorHandler.ts) |
| SSE | [src/events/eventBus.ts](../src/events/eventBus.ts) |
| Job 监听 | [src/hooks/job/useJobWatcher.ts](../src/hooks/job/useJobWatcher.ts) |
| 全局事件 | [src/hooks/job/useGlobalJobEvents.ts](../src/hooks/job/useGlobalJobEvents.ts) |
| 活动任务 | [src/hooks/job/useActiveWorkflowJobs.ts](../src/hooks/job/useActiveWorkflowJobs.ts) |
| 工作台布局 | [src/components/layout/AppLayout.tsx](../src/components/layout/AppLayout.tsx) |
| 新建流程 | [src/pages/projectCreate/index.tsx](../src/pages/projectCreate/index.tsx) |
| 剧本 | [src/pages/script/index.tsx](../src/pages/script/index.tsx) |
| 单集 | [src/pages/episodeDetail/index.tsx](../src/pages/episodeDetail/index.tsx) |
| 分镜 | [src/pages/storyboard/index.tsx](../src/pages/storyboard/index.tsx) |
| 任务中心 | [src/pages/job/index.tsx](../src/pages/job/index.tsx) |
| Mock | [src/mock/index.ts](../src/mock/index.ts) |

