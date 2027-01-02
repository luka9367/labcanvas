# LabCanvas 架构升级 RFC：从 AI 绘图工具到科研图表编译与评估平台

> 版本：v2.0（提案）  
> 范围：`luka9367/labcanvas` 全栈（FastAPI 后端 + React 前端 + 模型调用 + 存储/部署）  
> 目标：在不牺牲现有轻量体验的前提下，完成一次架构级升级，使项目在**可靠性、可扩展性、生成质量、可评估性、工程化与安全**六个维度形成代差。

---

## 1. 执行摘要

LabCanvas v0.20 已具备完整产品闭环：工作台、四模式生成、draw.io 编辑、项目管理、素材库、设置与测试连接。但从架构视角看，它仍然是一个**单进程、文件持久化、进程内长任务、直接调用单一模型供应商的 AI Wrapper**：

- 项目与设置是本地 JSON 文件，无法支撑并发写入、事务、查询、迁移与多实例部署；
- 生成任务绑定在 HTTP 请求生命周期内，无持久化状态机、无检查点、无断点续传、无幂等与重放；
- 模型输出直接是自由文本 / draw.io XML，缺少**领域中间表示（Figure IR）**，生成、布局、渲染、评估强耦合；
- 没有模型网关、配额/预算、熔断与统一重试，也没有可版本化的 Prompt / Evaluation 体系；
- 没有认证、租户隔离、审计、指标、Tracing 与成本账本。

**目标定位**：LabCanvas v2 = **AI-native Scientific Figure Compiler & Evaluation Platform**（AI 原生的科研图表编译器与评估平台）。

三条核心主线：

1. **Figure Compiler**：把“模型自由生成 XML”升级为 `Prompt/Document → FigureSpec（IR）→ 校验 → 确定性布局 → 多后端渲染（draw.io / SVG / PNG / PPTX）`。
2. **Durable Run Engine**：把生成流程升级为可恢复、可取消、可重放、可审计的持久化工作流，SSE 只是事件投影。
3. **Evaluation-First Loop**：内置确定性质量检查 + 校准后的 VLM/Human 评估 + Prompt/Model 版本回归门禁，让质量提升可度量、可 CI 化。

> 这三个能力是竞品最难快速复制的部分：它们把项目从“调用模型的页面”变成“有数据模型、编译器、运行时和评估闭环的系统”。

---

## 0. 实施进展（v0.21，持续更新）

| 能力 | 状态 | 说明 |
| --- | --- | --- |
| Run 持久化（SQLite/WAL）与事件日志 | ✅ 已落地 | `services/run_store.py`：`runs` + `run_events`，幂等唯一索引、检查/恢复中断任务 |
| Durable RunManager（后台执行、取消、重试、错误分类） | ✅ 已落地 | `services/run_manager.py`：信号量限流、协作式取消、`provider_*` 错误分类、`retry_of` 追踪 |
| `/api/v1/runs` API + 可恢复 SSE | ✅ 已落地 | 创建返回 `202`；`Idempotency-Key`；事件流支持 `Last-Event-ID` / `after` 回放；取消与重试 |
| 前端编辑器切换 Durable Runs | ✅ 已落地 | 创建 Run → SSE 重连（游标回放）→ 状态确认 → 自动保存；取消按钮调用服务端取消 |
| 测试 | ✅ 已落地 | `tests/test_runs.py` + `tests/test_api.py` 共 9 条；真实后端草稿生成 E2E 通过 |
| PostgreSQL/Alembic、对象存储、步骤级 checkpoint、独立 Worker 进程 | ⏳ 下一步（M1 余项） | 当前重启策略为标记 `interrupted` + 可重试，不静默续跑（避免重复计费） |
| FigureSpec v1.0 + 确定性编译器 + 几何质量 linter | ✅ 已落地（v0.22） | `domain/figure/spec.py` / `compiler.py` / `quality.py`；草稿模式产出 `FigureSpec`、draw.io XML、SVG 与质量报告；SVG 降级预览、前端 SVG→PNG 导出；质量 linter 已在测试中捕获并修复真实布局越界缺陷 |
| Prompt Registry + Golden Set Eval v1 + CI 门禁 | ✅ 已落地（v0.23） | `domain/prompt/registry.py`、`services/evaluation_service.py`、`data/golden_set.json`（12 例）；`/api/v1/evals*`，设置页一键基准；`.github/workflows/ci.yml` 运行 pytest + `--mode compiler --gate` |
| Model Gateway v1（退避重试、并发上限、熔断、结构化输出修复、按 Run 用量账本） | ✅ 已落地（v0.24） | `services/model_gateway.py`、`model_usage_store.py`、`model_context.py`；`/api/v1/models/health`、`/usage`；所有流水线通过依赖注入统一走网关 |
| Multi-Provider 链、故障转移与持久化日配额 | ✅ 已落地（v0.25） | `services/gateway_router.py`、`gateway_breaker.py`、`model_budget_store.py`；Provider 注册表（`zhipu` / `openai_compatible` / `ollama`）、按 Provider 独立熔断/并发池、SQLite 日配额与按 Provider 用量归因；`/api/v1/models/providers`、`/budget` |
| draw.io 回导 FigureSpec + 两趟重心法布局优化 | ✅ 已落地（v0.26） | `domain/figure/roundtrip.py`、`/api/v1/figures/parse`、`/optimize`；XML → IR → 质量重检 → 交叉最小化 → 重编译，编辑器一键「校验重排」 |
| PPTX 演示文稿导出（16:9 可编辑形状） | ✅ 已落地（v0.27） | `domain/figure/pptx_export.py`、`POST /api/v1/figures/pptx`；同一 `compute_layout` 编译为带箭头连接器的 PowerPoint 形状，测试用 python-pptx 回读校验 |
| Planner 回归接入网关 + 评估回归看板 | ✅ 已落地（v0.28） | `evaluation_service.run_evaluation(mode="planner")` 统一走 `get_model_gateway()`，按用例记录 `llm_used / gateway_status / repair_attempts`；设置页新增模式切换、趋势 sparkline、历史报告与用例明细 |
| 会员配额 + 多源模型通道（cloud/local/BYOK） | ✅ 已落地（v0.29） | `services/membership_store.py`、`quota_service.py`、`channel_service.py`；按设备计费（云端 1 次/成功 Run，本地与 BYOK 0 次），作者通道不限量；`/api/v1/quota` + 管理员授予接口；Run 记账（`runs.credits` 迁移）与 402 拒绝 |
| VLM Critic、ELK 布局、多租户 | ⏳ M2 余项与 M3–M4 | 设计见下文 §3–§6 |

---

## 2. 现状架构盘点

### 2.1 现状拓扑

```mermaid
flowchart LR
    U[Browser SPA<br/>React/Vite] -->|REST + SSE| API[FastAPI 单进程]
    API --> P[JSON 文件<br/>projects/*.json]
    API --> S[settings.json<br/>明文 API Key]
    API --> G[gallery.json<br/>单例常驻内存]
    API --> R[references 本地目录]
    API -->|进程内 async generator| PL[Pipelines<br/>draft / generate / assembly / auto]
    PL --> L[LLMService<br/>httpx → 智谱 AI]
    U -->|iframe| D[embed.diagrams.net]
    API -->|StaticFiles| ST[已构建静态资源]
```

### 2.2 量化基线

| 指标 | 现状 |
| --- | --- |
| 后端规模 | `backend/app` 42 个 Python 文件，约 6,532 行 |
| 前端规模 | `frontend/src` 18 个文件，约 4,082 行 |
| HTTP 接口 | 约 35 个路由（含 SSE、图库、素材、文档、助手等） |
| 持久化 | JSON 文件（项目、设置、上传素材）+ 静态目录 |
| 任务执行 | 进程内 `async generator`，与 HTTP 连接同生命周期 |
| 模型调用 | `LLMService` 直接用 `httpx` 调智谱（文本超时 200s / 图像 240s） |
| 遗留重复 | `assembly_pipeline.py` 与 `fixed_assembly_pipeline.py` 内容完全相同（15,870 字符）；另有旧版 `fixed_generate_pipeline.py` |
| 日志 | 中间件打印访问日志 + 业务代码中约 52 处 `print()`，无 trace / run id |
| 测试 | 5 条 API 冒烟测试（SPA 回退、项目 CRUD、设置掩码） |
| 认证/队列/追踪 | 无 |
| 前端状态 | 单一 `AppContext` + 手写 `fetchApi` 与自定义 SSE 解析 |
| 前端产物 | 约 297 KB JS（gzip ≈ 91 KB）+ 43 KB CSS，自托管字体 |

### 2.3 关键瓶颈与不足

| 领域 | 具体问题 | 业务影响 |
| --- | --- | --- |
| **持久化** | 每个项目一个 JSON；列表接口全量扫描目录；无锁、无事务、无 schema 版本；`settings.json` 全局单例 | 并发保存可能丢更新；项目增多后 list 变慢；无法多实例；备份/迁移困难；Render 免费实例重启丢数据 |
| **运行编排** | 生成在请求处理函数内执行；无 Run/Step 实体；无检查点、无队列、无租约、无重试策略；客户端断开与后台取消弱关联 | 进程重启/部署即丢任务；长任务占满 worker；无法重放、无法审计；生成失败后只能从头再来 |
| **领域模型** | 生成目标是自由文本与 XML；没有结构化 `FigureSpec`；Prompt 直接“拼 XML” | 模型输出不稳定；布局/重叠/文本溢出不可控；无法做图级别 diff、版本、跨格式导出；Prompt 改进无法沉淀为可复用资产 |
| **模型接入** | 单一供应商、全局 Key、无统一预算/限流/熔断；设置每次调用读取；模型质量与失败信息不可观测 | 供应商限流即整站抖动；无法接入本地模型/其他 Provider；成本与延迟不可归因 |
| **质量与评估** | 质量规则散落在 `quality_engine.py` / pipeline 中；无 golden set、无离线回归、无 CI 门禁 | Prompt 或模型一改，质量可能退化且无法察觉；无法证明“越来越强” |
| **可观测性** | 只有 access log 与 print；无请求/任务/模型调用链路；无指标、无告警 | 线上问题定位依赖翻日志；无 SLO；无法量化 P95 与失败率 |
| **安全与多租户** | 无登录与权限；API Key 明文存 JSON；CORS 可通配；上传与 URL 解析缺少服务端统一防线；单租户全局设置 | 不能公开多用户访问；密钥泄漏风险；审计缺失 |
| **前端工程化** | 页面级状态 + 全局 Context；手写类型与服务层；无服务端状态缓存、无错误边界、无前端测试；核心编辑依赖外部 iframe | 缓存/重试/一致性需重复实现；弱网体验差；测试不足；draw.io 不可达时编辑能力受限 |
| **代码健康** | 旧 `fixed_*` pipeline、`scripts/` 历史脚本、重复逻辑；无 CI；无依赖/安全扫描 | 维护成本高，新人理解成本高，改动风险大 |

**结论**：当前问题不是“再加几个功能”，而是需要一次围绕**数据、运行时、编译链路、评估闭环**的架构升级。

---

## 3. 目标架构

### 3.1 设计原则

1. **领域中心**：`FigureSpec`、`Run`、`Revision`、`PromptTemplate`、`Evaluation` 是核心领域对象；FastAPI、Postgres、draw.io 都只是可替换适配器。
2. **模块化单体 + 独立 Worker**：保留单体开发效率，但控制面（API）与执行面（Worker）进程隔离；不early microservices。
3. **持久化优先**：所有长任务先落库再执行；先写状态/事件，再做副作用；可恢复、可重放。
4. **确定性下沉**：能确定性校验/排版/渲染的，不交给模型；LLM 负责语义规划与风格决策。
5. **评估即门禁**：Prompt / Model / Renderer 变更必须经过离线评估与回归门禁。
6. **接口版本化与可逆**：`/api/v2` 与 v1 共存；每个关键架构选择保留替换接口（Storage、Provider、Queue、Renderer）。

### 3.2 目标拓扑

```mermaid
flowchart TB
    subgraph Client["Client"]
        SPA[React SPA<br/>TanStack Query + Run Store]
        CLI[CLI / SDK]
    end

    subgraph Edge["Edge"]
        GW[Reverse Proxy / API Gateway<br/>TLS · Rate Limit · Auth]
    end

    subgraph Control["Control Plane — FastAPI"]
        API[API Layer /v2<br/>projects · figures · runs · assets · eval]
        ID[Identity & Workspace<br/>OIDC / RBAC]
        RS[Run Service<br/>create/cancel/events replay]
        ES[Eval & Prompt Registry]
    end

    subgraph Data["Data Plane"]
        PG[(PostgreSQL 16<br/>+ JSONB + pgvector)]
        OBJ[(Object Storage<br/>local FS / S3 / MinIO)]
        REDIS[(Redis<br/>cache · rate limit · pub/sub)]
    end

    subgraph Runtime["Durable Runtime"]
        W[Worker Pool<br/>arq / Dramatiq 或内置 lease worker]
        WF[Run Executor<br/>Planner → Retriever → Composer → Compiler<br/>→ Renderer → Critic → Persist]
        MG[Model Gateway<br/>Provider Adapters · Budget · Breaker]
        RC[Renderer Pool<br/>SVG/PNG · draw.io XML · thumbnails]
        EV[Eval Worker<br/>geometry lint + VLM judge + golden set]
    end

    subgraph Obs["Observability"]
        OTEL[OpenTelemetry Collector]
        PROM[Prometheus / Grafana]
        LOG[Structured Logs / Audit]
    end

    SPA --> GW --> API
    CLI --> GW
    API --> ID
    API --> RS
    API --> ES
    RS --> PG
    RS --> OBJ
    RS --> REDIS
    RS -->|enqueue| W
    W --> WF
    WF --> MG
    WF --> RC
    WF --> PG
    WF --> OBJ
    ES --> EV
    EV --> PG
    EV --> OBJ
    API -.traces/metrics.-> OTEL
    W -.traces/metrics.-> OTEL
    MG -.traces/metrics.-> PROM
    API -.logs.-> LOG
```

### 3.3 后端模块划分（目标目录）

```text
backend/app/
├── api/                       # 传输层：仅做鉴权、参数校验、DTO 映射、HTTP 语义
│   ├── deps.py                # 统一依赖：当前用户/工作区/分页/幂等键
│   └── v2/                    # 新版 REST + SSE，v1 保留兼容适配器
├── application/               # 应用层用例编排（事务边界、权限、事件发布）
│   ├── projects/              # CreateProject / UpdateFigure / ListRevisions
│   ├── runs/                  # StartRun / CancelRun / ReadEvents / RetryStep
│   ├── assets/                # UploadReference / RegisterAsset / GC
│   ├── prompts/               # PublishPromptVersion / GoldenEval
│   └── ports/                 # Repository、ObjectStore、Queue、Provider 抽象
├── domain/                    # 纯领域层：零 FastAPI / SQL / httpx 依赖
│   ├── figure/                # FigureSpec、Node/Edge/Group、约束、版本、diff
│   ├── compiler/              # validator、layout planner、compiler interfaces
│   ├── run/                   # RunState 状态机、StepPolicy、RetryPolicy
│   ├── prompt/                # PromptTemplate、版本与渲染规则
│   ├── evaluation/            # Rubric、Metric、LintResult、EvalReport
│   └── shared/                # IDs、Result、Clock 等值对象
├── infrastructure/            # 适配器：实现 application/ports
│   ├── persistence/           # SQLAlchemy 2 + Alembic + Postgres/SQLite repos
│   ├── storage/               # 内容寻址对象存储（FS / S3 / MinIO）
│   ├── queue/                 # arq/Redis 或 Postgres lease queue
│   ├── models/                # Zhipu / OpenAI-compatible / local Ollama adapters
│   ├── renderers/             # drawio-xml / svg / png / pptx 编译器后端
│   ├── observability/         # OpenTelemetry、structlog、Prometheus
│   └── security/              # OIDC、RBAC、AES-GCM Key Vault
├── workers/                   # worker 入口：run worker / eval worker / gc worker
└── core/                      # 配置、装配（composition root）、生命周期
```

**依赖规则（CI 用 `import-linter` 强制）**：

```text
api ──► application ──► domain
              ▲
infrastructure┘  （只实现 ports，不反向依赖 api）
workers ──► application ──► domain
```

- `domain` 不得 import `fastapi`、`sqlalchemy`、`httpx`、`redis`；
- `api` 不得直接访问 Repository / ORM；
- 跨模块只能通过 `application/ports` 或领域事件；
- 禁止新增 `fixed_*` 式复制文件，旧文件在 Phase 0 删除。

### 3.4 前端模块划分

```text
frontend/src/
├── app/                       # 路由、Provider、ErrorBoundary、全局样式
├── pages/                     # 仅组合 features 的薄页面
├── features/
│   ├── workspace/             # 工作台、项目列表、示例提示词
│   ├── editor/                # 编辑器、Run 进度、导出菜单、参考图选择
│   ├── runs/                  # useRun / useRunEvents（SSE Last-Event-ID 重连）
│   ├── library/               # 图库、参考图、上传、预览
│   └── settings/              # Key 管理、连接测试
├── entities/                  # project / figure / asset 的 query hooks 与模型
├── shared/
│   ├── ui/                    # Button / Dialog / Toast / EmptyState 设计系统
│   ├── api/                   # OpenAPI 生成的类型化 client + SSE 解帧器
│   └── lib/                   # 格式化、下载、错误归一化
```

- **服务端状态**用 TanStack Query（缓存、失效、重试、乐观更新）；**本地 UI 状态**用 Zustand（仅编辑器草稿、弹窗、选中项）。
- **类型安全**：从 FastAPI OpenAPI 自动生成 TypeScript SDK（`openapi-typescript` + `orval` 或 `openapi-fetch`），不再手写接口类型。
- **Run 订阅**：SSE 事件携带递增 `seq`，断线重连带 `Last-Event-ID`，从服务端事件日志回放；一次性补齐缺失事件后恢复实时流。
- **错误处理**：统一 `ApiError`（code / message / retryable / requestId），页面级 ErrorBoundary + toast。
- **渲染**：SVG/HTML 预览作为一等公民；draw.io 仅作为“高级编辑”可插拔入口，失败可降级为 SVG 预览 + `.drawio` 下载。

---

## 4. 关键技术能力与设计决策

| # | 能力 | 方案 | 为什么需要 | 权衡 |
| --- | --- | --- | --- | --- |
| D1 | **FigureSpec 中间表示 + 编译器** | 定义强类型 `FigureSpec`（节点/边/分组/标注/布局约束/样式 token/引用）；LLM 只输出符合 JSON Schema 的 spec；校验后由确定性布局器与编译后端生成 draw.io XML、SVG、PNG、PPTX | 把“概率性文本”变成“可校验、可 diff、可复用、可多端渲染”的工程对象；是质量、缓存、协作的基础 | 前期需要设计 schema 与迁移旧 XML；模型需要按 schema 输出，Prompt 要重写；换来长期稳定性 |
| D2 | **持久化 Run Engine** | `runs` + `run_steps` + `run_events` 表；DB 事务写 run + outbox；Worker 以 `FOR UPDATE SKIP LOCKED`/租约拉取；每步 checkpoint；失败按策略重试；取消通过状态机 + 协作式检查；SSE 读事件日志 | 长任务不再随进程/连接死亡；可恢复、可取消、可审计、可重放；支撑并发 | 增加 DB 表与 Worker 进程；需处理幂等与恰好一次副作用；自研内核比引 Celery 更可控但必须严守测试 |
| D3 | **Model Gateway** | Provider 接口：`generate_text / generate_structured / generate_image / vision`；适配智谱、OpenAI-compatible、本地 Ollama；统一 token 计数、超时、重试、熔断、并发池、预算、日志脱敏 | 摆脱单供应商锁定；故障隔离；成本可观测；本地模型可接入 | 抽象层需要维护；结构化输出需做修复/二次校验；先做 2 个 Provider 验证接口 |
| D4 | **Prompt & Policy Registry** | Prompt 以版本化模板存在（`prompt_templates` 表 + git 审核），包含 schema、few-shot、负向约束、模型兼容矩阵；Run 固定记录 `prompt_version + model + params hash` | 质量归因、灰度和回滚；Prompt 成为资产而不是散落字符串 | 增加发布流程；需与 Eval 绑定，避免“版本很多但没有结论” |
| D5 | **Evaluation Harness + CI 门禁** | Golden set（100+ 论文/场景，含人工标注答案）+ 确定性 linters + VLM rubric 评审 + 人工抽检；输出可比较的 EvalReport；接入 CI | 让“更强”可度量；防止 Prompt/模型迭代导致退化；形成长期数据护城河 | 标注与维护成本；VLM judge 有偏置，需要校准与人工锚点；不追求全自动替代人 |
| D6 | **PostgreSQL + Object Storage** | Postgres 16 主存储（JSONB 存 spec、pgvector 做语义检索），S3/MinIO 存图片与导出物，内容寻址（SHA-256）；Redis 仅做缓存/限流/队列 | 事务、并发、索引、迁移、多实例与备份；素材去重与生命周期管理 | 运维复杂度上升；小部署可用 SQLite + 本地对象目录作为 dev 模式，但接口一致 |
| D7 | **多租户与密钥安全** | Workspace/User/RBAC；OIDC（或自托管单用户模式）；Provider Key 按工作区加密存储（AES-GCM envelope，主密钥来自 KMS/环境）；API 只返回掩码 | 允许团队/公开部署；避免当前全局 Key 与无认证风险 | 增加登录与数据迁移；本地单用户可关闭认证保持轻量 |
| D8 | **可观测性** | OpenTelemetry trace（API → run → step → model → render）；Prometheus 指标；structlog JSON 日志；每个 Run 的 `run_id` 贯穿；成本/延迟账本 | 定位失败与慢在哪里；SLO 兑现；容量规划 | 依赖 collector/存储；先以 OTLP 标准埋点，轻量环境可只输出 JSON 日志 |
| D9 | **前端服务端状态化** | TanStack Query + 生成的 OpenAPI client + SSE 回放 + ErrorBoundary；编辑器本地状态最小化 | 一致缓存、失效、重试与乐观更新；类型安全；弱网可恢复 | 增加一层学习成本；需要稳定 OpenAPI 契约 |
| D10 | **确定性优先的混合渲染** | 先确定性布局/渲染，再让 VLM 做审美评审与修正建议；禁止让模型直接“画绝对坐标 XML”作为唯一路径 | 把可验证问题从模型手里拿回来，减少重叠/溢出/漏边 | 需要构图算法与标签测量；模型自由度下降，但质量方差大幅下降 |

### 4.1 FigureSpec（IR）草案

```json
{
  "schemaVersion": "1.0",
  "kind": "pipeline",
  "title": "Retrieval-Augmented Generation",
  "nodes": [
    { "id": "input", "type": "process", "label": "Input", "subtitle": "Paper method", "group": "stage-1" },
    { "id": "retrieve", "type": "process", "label": "Retrieve", "subtitle": "Rules & context", "group": "stage-2" }
  ],
  "edges": [
    { "id": "e1", "from": "input", "to": "retrieve", "label": "", "style": "solid" }
  ],
  "groups": [],
  "annotations": [],
  "layout": { "direction": "LR", "engine": "sugiyama-v1", "spacing": { "nodeX": 48, "nodeY": 32 } },
  "style": { "theme": "academic-light", "accent": "#2D48F5", "font": "Inter" },
  "meta": { "language": "en", "citationIds": [] }
}
```

**编译链路**：

```text
Prompt/文档 → Planner（LLM 只产出 FigureSpec JSON）
           → Schema 校验 + 语义修复（缺节点/坏引用/无效标签自动修复或重试）
           → Layout Engine（确定性：分层/正交/圆形/时间线）
           → Geometry Linter（重叠、溢出、边交叉、对比度、字体、最小字号）
           → Renderer Backends（draw.io XML / SVG / PNG / PPTX）
           → Critic（确定性指标 + VLM rubric）→ 最多 N 轮定向修订
           → Revision 持久化（spec + render artifacts + eval report）
```

### 4.2 Run 状态机与事件模型

```mermaid
stateDiagram-v2
    [*] --> QUEUED
    QUEUED --> RUNNING: worker lease
    RUNNING --> SUCCEEDED: final artifact persisted
    RUNNING --> FAILED: non-retryable / retries exhausted
    RUNNING --> CANCELED: cancel requested at step boundary
    QUEUED --> CANCELED
    RUNNING --> QUEUED: lease lost / worker crash (requeue with attempt+1)
    FAILED --> QUEUED: manual retry
```

- `run_steps`：`(run_id, seq, step_key, kind, status, attempt, checkpoint_jsonb, error_code, started_at, ended_at)`；
- `run_events`：`(run_id, seq, type, payload_jsonb, created_at)`，SSE 以 `id: {seq}` 发送，断线用 `Last-Event-ID` 回放；
- **幂等**：`POST /runs` 接受 `Idempotency-Key`；同 key + 同 payload 在 TTL 内返回既有 Run，不重复调用模型；
- **取消**：`POST /runs/{id}/cancel` 仅写状态与取消令牌；worker 在步骤边界/流式读取中协作退出，不直接杀协程；
- **重试**：错误分类 `retryable` / `rate_limited` / `provider_error` / `validation_error`；指数退避 + 抖动，最多 3 次；非重试错误立即失败并给出可行动建议。

### 4.3 API v2 契约（核心）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `POST` | `/api/v2/runs` | 创建生成任务，返回 `202 {run_id, status}`；支持 `Idempotency-Key` |
| `GET` | `/api/v2/runs/{id}` | 查询 Run、步骤、用量、质量报告摘要 |
| `GET` | `/api/v2/runs/{id}/events` | SSE：`run.*` / `step.*` / `artifact.*` 事件；支持 `Last-Event-ID` |
| `POST` | `/api/v2/runs/{id}/cancel` | 取消 Run |
| `POST` | `/api/v2/runs/{id}/retry` | 失败 Run 重试（可指定从某 step 起） |
| `GET/POST/PUT/DELETE` | `/api/v2/projects` | 项目 CRUD（分页、搜索、游标） |
| `GET` | `/api/v2/figures/{id}/revisions` | 图表修订历史（spec、hash、来源、评估） |
| `GET` | `/api/v2/figures/{id}/render?format=svg\|png\|drawio` | 确定性渲染产物（带 ETag） |
| `POST` | `/api/v2/figures/{id}/imports/drawio` | 导入手工编辑的 draw.io XML，生成新 Revision |
| `POST` | `/api/v2/assets` | 内容寻址上传参考图/附件（MIME 魔数校验、大小/像素限制） |
| `POST` | `/api/v2/evals` | 触发 golden-set / Prompt 版本评估 |
| `GET` | `/api/v2/prompts` | Prompt 版本列表与发布状态 |

v1 路由保留兼容层；内部逐步迁移到 v2 用例。旧项目 JSON 迁移为 `figure_revision(legacy_xml, spec=null)`，打开时后台可尝试解析为 FigureSpec。

### 4.4 数据模型（核心表）

```text
workspaces(id, name, created_at)
users(id, email, name, oidc_sub)
memberships(workspace_id, user_id, role)
projects(id, workspace_id, name, description, created_at, updated_at, deleted_at)
figures(id, project_id, current_revision_id, created_at)
figure_revisions(id, figure_id, parent_id, spec_jsonb, spec_hash, source, created_by, created_at)
assets(id, workspace_id, sha256, mime, bytes, width, height, storage_key, kind, created_at)
references(id, workspace_id, asset_id, title, category, tags, style_description, paper_url, embedding vector(384))
provider_credentials(id, workspace_id, provider, ciphertext, key_version, last4, created_at)
runs(id, workspace_id, project_id, figure_id, idempotency_key, prompt, mode, prompt_version, model_config_jsonb, status, budget, usage_jsonb, error_code, created_at, started_at, ended_at)
run_steps(id, run_id, seq, step_key, kind, status, attempt, checkpoint_jsonb, error_jsonb, started_at, ended_at)
run_events(id bigserial, run_id, seq, type, payload_jsonb, created_at)
prompt_templates(id, name, version, content, schema_jsonb, status, metrics_jsonb, created_at)
evaluations(id, target_type, target_id, dataset_id, metrics_jsonb, judge_model, report_jsonb, created_at)
```

索引：`runs(workspace_id, created_at desc)`、`runs(idempotency_key)`、`run_events(run_id, seq)`、`figure_revisions(figure_id, created_at desc)`、`assets(sha256)`、`references.embedding`（ivfflat/hnsw）。

---

## 5. 关键短板、升级目标与验收标准

> 所有指标均为 v2 的**验收目标**（非当前实测基线）；每项必须配套自动化测试或可复现压测脚本，否则不视为完成。

### 5.1 性能

| 目标 | 验收标准 |
| --- | --- |
| 读接口低延迟 | 项目列表/详情/修订列表 p95 ≤ 150ms、p99 ≤ 300ms（1 万项目、10 万修订、单实例 2 vCPU） |
| 列表可扩展 | 分页游标；禁止全量目录扫描；100 并发 list 无错误，p95 ≤ 250ms |
| 首包进度 | 创建 Run 后 SSE 首个事件 p95 ≤ 500ms；队列等待 p95 ≤ 2s（5 rps 突发） |
| 生成耗时 | 草稿：p50 ≤ 8s，p95 ≤ 20s；图像：p50 ≤ 25s，p95 ≤ 55s（以固定 Mock Provider 测编排开销；真实 Provider 另建看板） |
| 吞吐 | 单 4 vCPU worker 节点：≥ 10 个并发草稿 Run 稳定完成，无任务丢失，p95 ≤ 30s |
| 前端性能 | LCP ≤ 2.0s（Fast 4G），INP ≤ 200ms，CLS ≤ 0.05；首屏 JS gzip ≤ 160KB；路由级代码分割 |

### 5.2 可靠性与数据

| 目标 | 验收标准 |
| --- | --- |
| 零丢失 | Worker 在任意 step 被 `SIGKILL`，Run 在重启后自动重排/恢复；10 次随机 kill 注入测试 0 丢失、0 重复副作用 |
| SSE 可恢复 | 断开连接后携带 `Last-Event-ID` 重连，事件不重不漏（逐 seq 校验） |
| 幂等提交 | 同一 `Idempotency-Key` 重复 POST 10 次，只创建 1 个 Run、只调用 Provider 1 次 |
| 取消及时 | 请求取消后，下一次 Provider 流式读取或当前 step 边界内退出；P95 停止时间 ≤ 2s；Run 终态为 CANCELED |
| 错误可诊断 | 100% 失败 Run 带结构化 `error_code`、`failed_step`、可重试标记与建议；不向用户返回原始堆栈 |
| 备份与恢复 | 每日自动备份 Postgres + 对象存储清单；RPO ≤ 24h，恢复演练 RTO ≤ 30min；恢复后项目/修订/素材数一致 |
| 可用性 | 公开部署月可用性目标 99.9%（单实例自托管目标 99.5%）；有健康检查、就绪检查与优雅停机 |

### 5.3 生成质量与可评估性

| 目标 | 验收标准 |
| --- | --- |
| IR 合法性 | 所有新生成结果的 `FigureSpec` JSON Schema 校验通过率 100%；draw.io XML 可打开率 100% |
| 图形质量 | Golden set：节点/边召回 ≥ 95%；文本溢出/节点重叠类缺陷率 ≤ 2%；平均 critic 轮次 ≤ 1.5 |
| 可编辑性 | 任意导出格式可从 Revision 重新生成（draw.io / SVG / PNG 字节一致或像素差 < 0.5%）；draw.io 手工编辑可导入为父 Revision 的子修订 |
| 评估可信度 | VLM rubric 与人工评分的 Spearman 相关 ≥ 0.75；人工抽检一致性 Cohen's κ ≥ 0.65；每季度重标定一次 |
| 质量门禁 | Prompt/模型/渲染器 PR 必须跑 golden set；核心指标不得显著回退（F1/recall 下降 > 1% 或缺陷率上升 > 0.5% 需人工豁免）；报告自动回写 PR |
| 可追溯 | 每个 Revision 可追溯 `run_id → prompt_version → model → prompt_hash → renderer_version`；随机抽查 20 条 100% 可还原 |

### 5.4 工程化与安全

| 目标 | 验收标准 |
| --- | --- |
| 测试体系 | 领域/应用层行覆盖率 ≥ 85%；OpenAPI 契约测试覆盖 100% 路由；Playwright E2E 覆盖 ≥ 12 条关键路径；单测 + 契约 + E2E 全绿才允许合并 |
| CI/CD | PR 门禁：import-linter、ruff、mypy/pyright（严格）、pytest、Vitest、Playwright smoke、前端构建、依赖漏洞扫描；主干提交可一键部署，回滚 ≤ 10 分钟 |
| 模块边界 | CI 中 import-linter 契约 0 违规；`domain` 层第三方框架依赖 0；重复代码（jscpd）< 3% |
| 可观测性 | 100% API/Run/Step/Model 调用带 `trace_id + run_id`；核心指标（QPS、p95、错误率、队列深度、Provider 延迟/错误、token 成本、worker 心跳）在 Grafana 看板可查；P1 告警 5 分钟内触发 |
| 安全基线 | OWASP ASVS L2 关键项通过；`pip-audit` / `npm audit` 无 high/critical；Key 在 DB 中密文存储、日志/响应 0 明文泄漏；SSRF 测试集 100% 拦截；上传按魔数/像素/大小校验；工作区 RBAC 隔离测试 100% 通过 |
| 代码健康 | 删除 `fixed_*` 重复管道与历史脚本；函数/模块规模与复杂度门禁；新增模块必须有 ADR 与 owner |

---

## 6. 分阶段迭代路线图

> 假设团队：2 名后端/平台工程师 + 1 名前端 + 0.5 名算法/评测；周期 16 周。单人开发按优先级不变、周期约 ×1.8。每阶段结束必须有可演示增量 + 验收报告。

### M0 · 基线与护栏（第 1 周，P0）

**范围**：冻结当前 v0.20 为基线；清理 `fixed_assembly_pipeline.py`、`fixed_generate_pipeline.py` 与剩余历史脚本；建立 CI（lint/type/pytest/build/Playwright smoke）；引入结构化日志与 `request_id`；定义错误码与 `ApiError` 规范；建立 ADR 目录与指标采集脚手架；梳理 Prompt/模型/渲染器现状基线。

**交付物**：CI 流水线、基线报告（性能/质量/失败模式）、ADR-001~003、依赖清单。
**验收**：主干 CI 全绿；基线报告包含延迟、成功率、缺陷样本清单。
**预期收益**：停止劣化，后续重构有安全网与对照基线。

### M1 · 持久化与 Durable Runtime（第 2–4 周，P0；v0.21 已落地 SQLite Run 内核与 SSE 回放，余项进行中）

**范围**：引入 Postgres + Alembic（dev SQLite）；实现 projects/figures/revisions/assets/runs/steps/events 仓储；对象存储抽象；DB-backed Durable Run Engine（租约、心跳、检查点、重试、取消、outbox）；SSE 事件日志与 `Last-Event-ID` 回放；`Idempotency-Key`；v2 Runs API；前端迁移 TanStack Query + 生成的 OpenAPI client + Run 流订阅；旧 JSON 项目一次性迁移脚本。

**里程碑 M1**：Worker 被 kill 后任务自动恢复；SSE 断线重连不漏事件；同一 Idempotency-Key 不重复计费；项目 10k 规模下列表 SQL 查询；旧项目迁移成功率 100%。

**验收**：故障注入 10/10 通过；幂等测试通过；API 契约测试全绿；前端 E2E 关键路径通过。
**预期收益**：从“演示工具”变成可靠的多实例服务基础；解决丢数据、丢任务、连接中断的核心痛点。

### M2 · FigureSpec / Compiler 与确定性质量（第 5–8 周，P0/P1；v0.22 已落地 v1 编译器与几何 linter，余项进行中）

**范围**：定义 `FigureSpec` JSON Schema（带版本与迁移）；实现 validator / semantic repair；确定性布局引擎（LR/TB、分组、时间线，预留 Sugiyama/ELK 适配器）；编译后端：draw.io XML、SVG、PNG（服务端渲染 + 缩略图）、PPTX（可选）；几何 linter（重叠/溢出/边交叉/对比度/字号/标签）；draw.io 导入为 Revision 的手工编辑链路；前端预览/质量报告/版本对比 UI；将现有 4 条 pipeline 重构为可组合 Step 函数（Planner / SpecComposer / Critic），移除自由文本 XML 直出路径（保留兼容回退）。

**里程碑 M2**：Golden set 100 条样本上 Schema 通过率 100%；节点/边召回 ≥ 95%；重叠/溢出缺陷率 ≤ 2%；同一 Revision 的 draw.io/SVG/PNG 渲染可追溯一致。

**验收**：每个生成结果都有 FigureSpec + 质量报告；手工编辑生成子修订；回归基线对比报告。
**预期收益**：核心竞争壁垒形成——从“让模型画图”变成“编译并验证图表”；质量方差显著下降，导出/编辑不再依赖单一路径。

### M3 · Model Gateway、Prompt Registry 与 Eval CI（第 9–12 周，P1；v0.23–v0.25 已落地 Golden Set 门禁、Model Gateway v1 与多 Provider/持久化配额）

**范围**：Model Gateway（智谱、OpenAI-compatible、Ollama 本地适配；结构化输出与 schema 修复；并发池、限流、熔断、预算、成本账本）；Provider 密钥加密与工作区隔离；Prompt Registry（模板版本、模型兼容矩阵、A/B 实验）；Evaluation Harness（确定性 linter + 校准 VLM judge + 人工锚点）；CI 质量门禁与 Eval 看板；OpenTelemetry + Prometheus + Grafana + 告警；压测与 SLO 验收。

**里程碑 M3**：两 Provider 可切换/降级；Prompt 发布需通过 golden-set 门禁；全链路 trace 可在 Jaeger 查看；压测达标（见 §5.1）。
**验收**：故障注入 Provider 429/超时/500 时自动熔断与降级；成本报表按工作区/Run 可查；评估报告与人工评分相关性达标。
**预期收益**：摆脱单供应商与黑盒调参；质量迭代有数据闭环；具备专业级可观测性与成本可控性。

### M4 · 多租户、协作与生态（第 13–16 周，P2）

**范围**：Workspace/成员/RBAC/OIDC 登录（可配置单用户本地模式）；pgvector 语义素材检索与风格推荐；多人协作（Yjs CRDT on FigureSpec + 在线 presence + 评论/审阅，WebSocket 仅此场景）；CLI/SDK 与 Webhook；Renderer/Provider 插件协议；公开 API 配额与审计；多租户隔离测试与安全渗透检查；成本/用量计费基础。

**里程碑 M4**：同一项目 3 人实时协作编辑无冲突；跨工作区访问测试 100% 拒绝；插件可在不改核心代码前提接入新渲染器/模型；CLI 可创建项目并发起 Run。
**验收**：RBAC/租户隔离测试全绿；协作冲突 fuzz 测试通过；SDK 示例与文档完整。
**预期收益**：从个人工具升级为可交付团队/实验室的 AI 图表平台，形成生态与数据壁垒。

### 路线图总览

| 阶段 | 周 | 优先级 | 关键里程碑 | 主要收益 |
| --- | --- | --- | --- | --- |
| M0 基线与护栏 | 1 | P0 | CI 全绿 + 基线报告 | 风险可控 |
| M1 持久化与 Runtime | 2–4 | P0 | 崩溃恢复 / 幂等 / SSE 回放 | 可靠性与可扩展底座 |
| M2 Figure 编译器 | 5–8 | P0/P1 | Golden set 质量达标 + 多端渲染 | 核心技术壁垒 |
| M3 网关 / 评估 / 可观测 | 9–12 | P1 | 双 Provider + Eval 门禁 + SLO | 质量与成本闭环 |
| M4 多租户 / 协作 / 生态 | 13–16 | P2 | RBAC + 协作 + 插件/SDK | 平台化与商业化 |

---

## 7. 迁移策略与兼容性

1. **绞杀者模式（Strangler）**：v1 API 与 v2 并行；前端按 feature 逐步切换（先工作台/项目读取 → 编辑器 Run 流 → 图库 → 设置）；v1 在 M3 末冻结新功能，仅做安全修复。
2. **数据迁移**：一次性脚本扫描 `backend/app/data/projects/*.json` → `projects / figures / figure_revisions`；旧 `diagram_data.xml` 存为 `legacy_xml`；能解析的尝试转换为 FigureSpec，失败则保留 legacy 可编辑；设置迁移到 `provider_credentials`（密文）与 workspace 配置。
3. **双写与校验**：M1 期间 v1 写入同时记录迁移日志；迁移后抽样比对项目数、名称、XML hash、更新时间；回滚开关保留读旧 JSON 能力 2 个迭代。
4. **旧 XML 兼容**：M2 的 draw.io 编辑器仍可打开 legacy XML；保存时同时写修订，不强迫用户立即转 Spec。
5. **特性开关**：`RUN_ENGINE_V2`、`FIGURE_SPEC_COMPILER`、`EVAL_GATE`、`MULTI_TENANT` 按工作区灰度；出现异常一键回退到旧 pipeline（`AUTO` 模式保留 legacy 回退分支，但记录指标）。
6. **不破坏现有数据**：`backend/app/data/references` 与静态图库迁移到对象存储时保留原路径映射，旧 URL 兼容。
7. **ADR 记录**：每个关键决策（D1–D10）落 `docs/adr/`，包含背景、备选方案、选择与撤销条件。

**回滚条件示例**：M1 上线后 24h 内若 Run 恢复失败率 > 0.5% 或重复扣费事件 > 0，自动关闭 v2 Run 开关回退到 v1 SSE 路径（数据仍双写）。

---

## 8. 风险与对策

| 风险 | 影响 | 对策 |
| --- | --- | --- |
| 范围过大、16 周做不完 | 半成品上线 | 严守 M0→M1 先保证可靠底座；M2 的 FigureSpec 先只覆盖 3 类图（流程图/架构图/时间线）；M4 可裁剪 |
| FigureSpec 设计过度复杂 | 模型难产出、开发慢 | 最小可用 schema（10 个字段）→ 真实样本驱动演进；保留 legacy XML 回退与 schema 版本迁移 |
| 自研 Run Engine 出现并发 Bug | 丢任务/重复执行 | 以 DB 事务 + `SKIP LOCKED` + 租约 fencing token 实现；故障注入测试纳入 CI；每步幂等键 `(run_id, step_key, attempt)` |
| Postgres/Redis/S3 运维成本 | 小部署复杂 | 提供单机 Docker Compose（Postgres + MinIO 可选）；本地开发用 SQLite + FS；接口统一，部署可降级 |
| draw.io 不可达 | 编辑体验受损 | M2 将 SVG 预览/导出设为一等公民；draw.io 作为高级编辑插件；缓存静态编辑器资源评估自托管 |
| VLM judge 不公平/漂移 | 评估失真 | 人工标注锚点 + 定期重标定 + 成对比较 + 指标置信区间；禁止单一模型自评自判 |
| Provider 条款/限流变化 | 生成中断 | Gateway 多 Provider 适配、超时/退避/熔断、降级到本地模型或模板模式；对外展示失败原因与 ETA |
| 迁移丢数据 | 用户不信任 | 双写 + 校验脚本 + 24h 回滚开关；迁移前自动备份并保留旧文件只读副本 |

---

## 9. 为什么这套方案“遥遥领先现有项目”

| 维度 | 现状 v0.20 | 目标 v2 |
| --- | --- | --- |
| 本质 | LLM 调用 + JSON 文件 + 进程内 SSE | 持久化工作流 + Figure IR 编译器 + 模型网关 + 评估平台 |
| 数据 | 本地 JSON，无事务/迁移/并发保护 | Postgres 事务 + 版本化修订 + 内容寻址对象存储 |
| 任务 | 请求绑定，进程重启即丢 | 持久化状态机、检查点、租约、重试、取消、SSE 回放 |
| 生成质量 | 依赖模型直出 XML 与散落规则 | FigureSpec 强约束 + 确定性布局 + 几何 linter + 校准评估 |
| 模型 | 单供应商、全局明文 Key | 多 Provider 网关、熔断/配额/预算、密钥密文与工作区隔离 |
| 可观测 | 访问日志 + print | OTel trace + Prometheus + 成本/延迟账本 + 告警 |
| 工程化 | 5 条冒烟测试、无 CI | 分层架构、契约测试、E2E、质量门禁、一键部署回滚 |
| 前端 | 全局 Context + 手写 fetch/SSE | Query 缓存 + 生成式类型 SDK + 断线回放 + 可插拔预览 |
| 可复制性 | 功能易被复制 | 难复制的是 golden set / eval 闭环 / 编译器 / 运行账本与数据资产 |

其技术难度与含金量集中在三处真正有壁垒的工程：**（1）FigureSpec 编译器让输出可验证、可演进；（2）Durable Run Engine 让长任务在真实云环境可靠运行；（3）Evaluation CI 让质量迭代形成复利**。其余模块（网关、可观测、多租户、协作）围绕这三点形成平台化护城河。

---

## 10. 立即启动的 10 个 Backlog 项（M0/M1）

1. 删除 `fixed_assembly_pipeline.py`、`fixed_generate_pipeline.py`；为 pipeline 建立单一入口与回归快照。
2. 建立 CI：`ruff + mypy + import-linter + pytest + vitest + playwright + npm build`，并加依赖漏洞扫描。
3. 定义 `ApiError` 错误码表（`provider_rate_limited`、`provider_timeout`、`spec_invalid`、`render_failed`、`run_canceled` 等）并统一前后端映射。
4. 引入 `structlog` + `request_id` 中间件；把 52 处 `print()` 替换为结构化日志。
5. 建立 `docs/adr/0001-modular-monolith.md` 等 3 篇 ADR（单体+worker、Postgres+对象存储、FigureSpec）。
6. 设计并评审 `FigureSpec` v0 schema 与 30 条真实样本标注（覆盖流程图、架构图、时间线）。
7. 实现 `runs/run_steps/run_events` 表与最小 Worker（租约 + 心跳 + 幂等 step 执行器），先跑 `draft` 模式。
8. 实现 `/api/v2/runs` + SSE `Last-Event-ID` 回放；前端做一个 feature flag 的 Run 面板联调。
9. 建立 golden set v0（30 条）+ 确定性 linter（schema 校验、XML 可打开、节点/边召回）先跑起来。
10. 编写故障注入测试：worker kill、SSE 断线、重复 POST、Provider 429/500、上传恶意文件与 SSRF 测试用例。

---

*本 RFC 作为 LabCanvas v2 的设计基线；后续每个里程碑启动前补充对应 ADR 与验收脚本，并在 PR 中附上指标对比。*
