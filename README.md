# LabCanvas

**把论文里的方法描述，变成可编辑的流程图、架构图与高保真插图。**

LabCanvas 是一个面向科研人员的 AI 图表工作台：输入一段方法描述，即可通过智谱 AI 免费模型生成可继续编辑的 draw.io 流程图，或直接生成 publication-ready 的插图与信息图。内置项目管理、参考图库、PNG / SVG / XML 导出与 API Key 安全配置。

> 架构升级方案（Durable Run Engine、FigureSpec 编译器、Model Gateway、Evaluation CI 与 16 周路线图）见 [docs/ARCHITECTURE_V2.md](docs/ARCHITECTURE_V2.md)。

![LabCanvas workspace](docs/screenshots/home.webp)

## 功能

- **四种生成方式**：自动（AI 选择合适路径）、草稿（可编辑 draw.io XML）、图像（CogView 高保真插图）、组装（结构化拼装）
- **会员配额与多源模型通道（v0.29）**：按设备（`X-Client-Id`）配额计费——云端通道（GLM-4-Flash / CogView-3-Flash）每成功 Run 消耗 1 次，免费版 5 次/日、Pro ¥29/月 20 次/日、作者通道不限量；本地通道（Ollama / Cherry Studio AMD 网关的 DeepSeek·Qwen·MiniCPM）与自定义 BYOK 通道 0 次计费且不受额度限制；`GET /api/v1/quota`、`PUT /api/v1/quota/membership`（管理员令牌）；图像生成固定走云端。
- **评估回归看板（v0.28）**：Planner 模式回归经 Model Gateway 真实调用（未配置 Key 自动回退模板计划并计入回退数），设置页新增模式切换、质量分趋势 sparkline、历史报告与 12 例用例明细，让「评估即门禁」的回归曲线可见。
- **PPTX 演示文稿导出（v0.27）**：把同一套确定性分层布局编译成一页 16:9 可编辑 PPTX（python-pptx），节点为可改文字的形状、连线为带箭头连接器，支持虚线与边标签；导出菜单新增「PPTX 演示文稿」。
- **FigureSpec 双向回导与布局优化（v0.26）**：把 draw.io 手工编辑结果反向解析为 `FigureSpec`，校验保真度并重跑质量门禁；两趟重心法（barycenter）最小化连线交叉，再确定性重编译 XML/SVG；编辑器提供一键「校验重排」。
- **Multi-Provider Gateway（v0.25）**：在 v0.24 网关之上增加 Provider 注册表与有序故障转移链（`zhipu` / `openai_compatible` / `ollama`，通过 `LABCANVAS_PROVIDER_CHAIN` 编排）、按 Provider 独立的熔断器与并发池、SQLite 持久化每日调用/Token 配额（超额自动切下一 Provider），以及 `/api/v1/models/providers`、`/budget` 与设置页配额面板。
- **Model Gateway（v0.24）**：统一收束所有模型调用，具备指数退避快速重试、并发上限、熔断/半开探测、结构化 JSON 输出校验与自动修复、按 Run/Request 关联的 token/延迟/错误账本；`/api/v1/models/health` 与设置页可实时查看网关状态。
- **Prompt 版本化与 Golden Set 评估（v0.23）**：草稿规划 Prompt 以 `draft-plan:v1.0/v1.1` 注册并记录 hash；内置 12 例学术图表 Golden Set，提供确定性编译器基准、节点/连接召回与质量门禁，可在设置页一键运行，也通过 GitHub Actions CI 把守。
- **FigureSpec 编译器与质量门禁（v0.22）**：草稿模式先把模型规划归一化成强类型 `FigureSpec`，再由确定性分层布局编译出 draw.io XML 与 SVG，并运行 XML 有效性、节点重叠、越界、悬空边、标签覆盖等检查，展示质量分；draw.io 不可达时自动显示 SVG 预览并仍可导出 SVG / PNG / .drawio。
- **Durable Runs（v0.21）**：生成任务先落库再执行；支持 `Idempotency-Key` 幂等创建、`Last-Event-ID` / `after` 的 SSE 事件回放、取消、失败分类与重试；服务重启时自动把中断任务标记为 `interrupted`，不静默重复计费
- **真正可用的编辑器**：draw.io 嵌入编辑器 + 超时兜底与重试；无网络环境或加载失败时给出明确说明，不无限转圈
- **项目管理**：生成后自动保存到工作台，支持继续编辑、重命名、删除、从项目链接直接打开
- **导出**：PNG、SVG、draw.io XML、PPTX 演示文稿；图像模式支持 PNG 下载
- **参考图**：从内置参考图库 / 论文图库中选择，或上传自己的参考图（PNG / JPG / WebP，≤ 8 MB）
- **素材库**：按分类、关键词筛选；预览论文插图与元数据；管理上传的参考图
- **设置**：API Key 仅保存在服务端并以掩码回显；支持测试连接、清除密钥
- **仅使用免费模型**：固定 GLM-4-Flash + CogView-3-Flash，不调用付费模型
- **响应式**：桌面端三栏工作区，移动端抽屉导航与纵向编辑器布局

## 界面预览

| Workspace | Figure editor |
| --- | --- |
| ![Workspace](docs/screenshots/home.webp) | ![Figure editor](docs/screenshots/editor.webp) |
| ![Reference library](docs/screenshots/gallery.webp) | ![Settings](docs/screenshots/settings.webp) |

## 快速开始

环境要求：**Python 3.10+**（推荐 3.12）、**Node.js 18+**（推荐 20+）。

### 方式一：单服务运行（推荐，一条命令访问）

```bash
# 1. 构建前端并同步到后端静态目录
cd frontend
npm ci
npm run build:app     # tsc + vite build + 同步到 backend/app/static

# 2. 启动后端（同时托管前端页面）
cd ../backend
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8001
```

打开 <http://localhost:8001>。前端路由（`/editor`、`/gallery`、`/settings` 等）由后端自动回退到 `index.html`，刷新与直接访问均不会 404。

### 方式二：前后端开发模式

```bash
# 终端 A：后端（8001）
cd backend
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8001

# 终端 B：前端（3001，/api 与 /static 代理到 8001）
cd frontend
npm install
npm run dev
```

打开 <http://localhost:3001>。

### 配置模型 API Key

1. 访问 [bigmodel.cn](https://bigmodel.cn) 注册并创建一个 API Key
2. 打开 LabCanvas 的 **设置** 页面，粘贴 Key 并保存
3. 点击 **测试连接**，状态显示“已配置”即可开始生成

> 说明：未配置 Key 时，**草稿模式**仍可使用基础模板回退生成；完整的 AI 规划、图像生成与组装需要配置 Key。API Key 只保存在服务端的 `backend/app/data/settings.json` 中（已加入 `.gitignore`），不会写入浏览器缓存，也不会通过接口明文返回。

## Docker 部署

```bash
docker build -t labcanvas .
docker run --rm -p 8001:8001 --name labcanvas labcanvas
```

打开 <http://localhost:8001>。如需持久化项目与上传的参考图，可挂载数据目录：

```bash
docker run --rm -p 8001:8001 -v labcanvas-data:/app/backend/app/data labcanvas
```

## 部署到云平台

### 单服务（Render / 任意容器平台）

- 使用仓库根目录的 `Dockerfile` 部署，或使用 `backend/render.yaml`（Root Directory 设为 `backend`）
- 启动命令：`uvicorn app.main:app --host 0.0.0.0 --port $PORT`
- 生产环境可设置 `CORS_ALLOW_ALL=true`（分域部署时）或 `CORS_ORIGINS=https://your-frontend.example`
- 静态资源（含已构建前端与图库）随 `backend/app/static` 一起部署；镜像/服务为单实例，数据存储在本地 JSON 文件

### 前后端分离（Vercel + Render）

1. 先把后端部署到 Render，获得地址
2. 修改 `frontend/vercel.json` 中的 `REPLACE_WITH_RENDER_URL` 为实际后端地址（`/api/:path*` 会被反向代理）
3. 在 Vercel 导入 `frontend` 目录，构建命令 `npm run build`，输出目录 `dist`

## 配置项

| 环境变量 | 说明 | 默认值 |
| --- | --- | --- |
| `LLM_API_KEY` | 初始文本 / 图像 API Key 回退值 | 空 |
| `LLM_BASE_URL` | 智谱 AI API Base URL | `https://open.bigmodel.cn/api/paas/v4` |
| `CORS_ALLOW_ALL` | 允许所有跨域来源 | 关闭 |
| `CORS_ORIGINS` | 允许的跨域来源（逗号分隔） | localhost / diagrams.net |
| `GALLERY_CDN_BASE` | 素材图 CDN 前缀（可选） | 空 |
| `LABCANVAS_PROVIDER_CHAIN` | 有序 Provider 故障转移链，逗号分隔（`zhipu` / `openai_compatible` / `ollama`） | `zhipu` |
| `LABCANVAS_OPENAI_BASE_URL` / `LABCANVAS_OPENAI_API_KEY` / `LABCANVAS_OPENAI_TEXT_MODEL` | OpenAI-compatible 备用 Provider 配置 | 空 / 空 / `gpt-4o-mini` |
| `LABCANVAS_OLLAMA_BASE_URL` / `LABCANVAS_OLLAMA_TEXT_MODEL` | 本地 Ollama 备用 Provider 配置 | `http://127.0.0.1:11434/v1` / `qwen3.5:2b` |
| `LABCANVAS_QUOTA_FREE` / `LABCANVAS_QUOTA_PRO` | 云端通道每日额度（免费版 / Pro） | `5` / `20` |
| `LABCANVAS_AUTHOR_CLIENT_IDS` | 作者设备 ID（逗号分隔，云端不限量） | 空 |
| `LABCANVAS_ADMIN_TOKEN` | 会员授予接口的管理令牌（未设置则接口 403） | 空 |
| `LABCANVAS_LOCAL_MODEL_URL` / `_KEY` / `_TEXT_MODEL` | 本地通道模型源（Cherry Studio AMD 网关 / Ollama） | `http://127.0.0.1:23333/v1` / 空 / `minicpm` |
| `LABCANVAS_CUSTOM_BASE_URL` / `_API_KEY` / `_TEXT_MODEL` / `_IMAGE_MODEL` | 自定义 BYOK 通道（用户自带 API） | 空 |

> 默认仅使用免费模型：文本 / 组件 `glm-4-flash`，图像 `cogview-3-flash`。启用备用 Provider 时会在主 Provider 熔断、重试耗尽或日配额耗尽后自动故障转移，并在用量账本中按 Provider 归因。

## 项目结构

```text
.
├── backend/
│   ├── app/
│   │   ├── api/v1/endpoints/   # generate / projects / settings / gallery / references / ...
│   │   ├── services/           # prompt、quality、pipeline、gallery、settings 等
│   │   ├── static/             # 已构建前端 + gallery 图片 + favicon
│   │   └── data/               # 运行数据（projects / references / settings，默认不入库）
│   ├── tests/                  # pytest 接口与 SPA 回退测试
│   ├── requirements.txt
│   └── render.yaml
├── frontend/
│   ├── src/
│   │   ├── pages/              # Home / Editor / Gallery / Settings / NotFound
│   │   ├── components/         # Layout、DrawIOEditor、ReferenceGallery、Toast、ConfirmDialog…
│   │   ├── contexts/           # AppContext
│   │   └── services/api.ts
│   ├── scripts/sync-static.mjs # 构建产物同步到 backend/app/static
│   └── package.json
├── docs/screenshots/
├── Dockerfile
└── README.md
```

## 测试与构建检查

```bash
# 后端接口 / SPA 回退 / 设置掩码 / 项目 CRUD / Durable Runs 测试
cd backend
python -m pytest -q tests

# 前端类型检查 + 生产构建
cd frontend
npm run build
```

## API 摘要

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `POST` | `/api/v1/generate/stream` | 兼容的直连 SSE 生成（`auto` / `draft` / `generate` / `assembly`） |
| `POST` | `/api/v1/runs` | 创建持久化生成任务（`202`，支持 `Idempotency-Key`；结果含 `figure_spec`、`svg`、`quality_report`） |
| `GET` | `/api/v1/runs` / `/api/v1/runs/{id}` | 任务列表 / 状态、结果与错误分类 |
| `GET` | `/api/v1/runs/{id}/events` | 可恢复 SSE 事件流（`Last-Event-ID` / `after` 回放） |
| `POST` | `/api/v1/runs/{id}/cancel` / `/retry` | 取消活动任务 / 以新 Run 重试 |
| `GET` | `/api/v1/evals/golden` / `/prompts` | Golden Set 样例 / Prompt 版本注册表 |
| `POST` / `GET` | `/api/v1/evals` | 运行评估（compiler/planner）/ 历史报告列表 |
| `GET` | `/api/v1/evals/latest` / `/{id}` | 最近一次或指定评估报告 |
| `GET` | `/api/v1/models/health` / `/usage` | Model Gateway 熔断/并发状态与用量账本 |
| `GET` | `/api/v1/models/providers` | Provider 注册表、故障转移链与就绪状态 |
| `GET / PUT` | `/api/v1/models/budget` / `/budget/{provider}` | 每日调用/Token 配额查询与持久化更新 |
| `GET` | `/api/v1/quota` | 当前设备（`X-Client-Id`）的会员等级与每日额度 |
| `PUT` | `/api/v1/quota/membership` | 管理员授予会员等级（`X-Admin-Token`） |
| `POST` | `/api/v1/figures/parse` / `/optimize` | draw.io XML 回导 FigureSpec 与质量校验 / 重心法交叉最小化重排 |
| `POST` | `/api/v1/figures/pptx` | 由 draw.io XML 编译可编辑 16:9 PPTX（`application/vnd…presentationml.presentation`） |
| `GET / POST` | `/api/v1/projects` | 项目列表 / 新建项目 |
| `GET / PUT / DELETE` | `/api/v1/projects/{id}` | 获取 / 保存 / 删除项目（含 `diagram_data`） |
| `GET / POST` | `/api/v1/settings` | 获取（掩码）/ 更新设置 |
| `POST` | `/api/v1/settings/test` | 测试当前 Key 是否可用 |
| `GET` | `/api/v1/gallery` | 论文图库列表（支持 `?category=`） |
| `GET / POST / DELETE` | `/api/v1/references` | 内置参考图与上传参考图管理 |
| `GET` | `/health` | 健康检查 |

## 已知边界与说明

- **模型网关 v1**：默认 Provider 为智谱 AI 免费模型，内存熔断器在进程重启后重置；用量账本写入 `backend/app/data/runs.db`，可通过 `/api/v1/runs/{id}` 关联查看。多 Provider 适配（OpenAI-compatible / Ollama）和持久化配额见架构 RFC M3。
- **评估模式**：Golden Set 的 `compiler` 模式无需 API Key，可在 CI 中零成本运行并守门；`planner` 模式会实际调用草稿规划模型（需配置 Key），用于 Prompt / 模型版本对比。
- **FigureSpec 编译器 v1**：当前覆盖草稿模式的流程/架构/时间线类图表，使用确定性分层布局与几何 linter；组装模式和图像模式仍沿用现有管线，视觉级 VLM Critic、draw.io 手工编辑回导 FigureSpec、PPTX 后端见架构 RFC M2。
- **Durable Runs v1**：任务与事件默认持久化在 `backend/app/data/runs.db`（SQLite WAL，已 `.gitignore`），单节点内由后台 asyncio 任务执行。服务重启后，运行中的任务会被标记为 `interrupted` 并可调用 `/retry` 重试（不做步骤级静默续跑，避免重复调用模型）；步骤级检查点、独立 Worker 消费进程、PostgreSQL / 对象存储属于 `docs/ARCHITECTURE_V2.md` 中 M1 的后续工作。
- **draw.io 编辑器**通过 `embed.diagrams.net` 加载（可用 `VITE_DRAWIO_URL` 覆盖）。若网络不可达，编辑器会在 12 秒后显示明确错误与重试入口，并提示通过右上角「导出」下载 `.drawio` 文件；图像模式不依赖 draw.io。
- **单租户设计**：项目、设置与 API Key 保存在服务端本地文件中，适合个人或小团队自托管；若要公开多用户访问，请在前面增加身份认证并隔离用户数据。
- **图库数量**：仓库自带的 `backend/app/static/gallery/` 包含全部参考图；若部署时该目录为空，素材库会展示友好的空状态，仍可使用上传的参考图。
- 本项目仅使用智谱 AI 免费模型；模型输出质量受上游服务影响，生成后可随时导出到 draw.io 进一步精修。

## License

[MIT](LICENSE)
