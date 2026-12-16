# 基于大语言模型的智能文档管理与知识问答系统

当前进度：阶段六进行中。阶段一至五（工程骨架、用户系统、文档入库、RAG 问答、混合检索与管理后台）已完成；
阶段六已落地 OCR、旧版 Office 与图片解析、运行状态页、关键词检索修复与测试体系收口。
各阶段详情见 `docs/phases/`，当前状态与验证记录见 `docs/CURRENT_STATUS.md`、`docs/VALIDATION_LOG.md`。

## 技术栈
- 前端：React 18 + TypeScript + Vite 5（无 UI 组件库，自写样式与哈希路由）
- 后端：Python + FastAPI + SQLAlchemy 2.0 + Alembic
- 数据库：PostgreSQL 16 + pgvector（业务数据、向量、全文检索列同库）
- 文档解析：PyMuPDF（回退 pypdf）、python-docx、openpyxl、python-pptx、LibreOffice（旧版 Office）、RapidOCR（扫描件与图片）
- 模型接入：对话模型支持 OpenAI-compatible API、Ollama 与 fake 演示 Provider；Embedding 支持 Ollama、OpenAI-compatible API、sentence-transformers 与 hash 演示模式

## 环境要求
- Windows 10/11
- Python 3.11 – 3.13（当前实测环境为 3.13.12，锁定版本见 `backend/requirements.lock`）
- Node.js LTS（实测 22.x）
- Git
- PostgreSQL 16 + pgvector：可用 Docker Desktop，也可以用交付包自带的便携式 PostgreSQL（`_pg/` + `pgdata/`）

## 1. 启动数据库
方式一（Docker）：
```powershell
docker compose up -d db
docker compose ps
```

方式二（便携式 PostgreSQL，无需 Docker）：
```powershell
# 在交付包根目录（包含 _pg 与 pgdata 的那一层）
.\_pg\bin\pg_ctl.exe -D .\pgdata -l .\pgdata\server.log start
```

## 2. 配置后端
```powershell
cd backend
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt          # 需要严格复现时用 pip install -r requirements.lock
Copy-Item ..\.env.example ..\.env
alembic upgrade head          # 建表（阶段二起必须执行，当前 head 为 0005）
uvicorn app.main:app --reload
```
创建管理员账号（可选，用于访问管理接口与运行状态页；口令请自行设定，不要写进脚本）：
```powershell
python -m scripts.create_admin --username admin --password "<你的口令>"
```
运行测试（需要数据库已启动；API 测试会自动创建并使用 `intelligent_qa_test` 库，不影响开发库）：
```powershell
pip install -r requirements-dev.txt
pytest
```
如果 PowerShell 禁止激活脚本，可在当前终端运行：
```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

后端地址：http://127.0.0.1:8000  
接口文档：http://127.0.0.1:8000/docs  
健康检查：http://127.0.0.1:8000/health 、`/health/db`（公开；数据库不可用时返回 503）  
运行状态：`GET /health/system`（**仅管理员**，只读，命中缓存不触发远程调用）；`POST /health/system/refresh` 强制重新探测（会真实调用向量化与对话模型，按用户限频 3 次/分钟）

## 3. 启动前端
另开一个 PowerShell 窗口：
```powershell
cd frontend
npm install
npm run dev
```
前端地址：http://localhost:5173（默认只监听本机；确需局域网访问时再自行加 `--host`）

## 4. Embedding 模型（阶段三起必需）
默认使用 Ollama 的 bge-m3（1024 维）：
```powershell
ollama pull bge-m3
```
没有 Ollama 时可在 `.env` 设置 `EMBEDDING_PROVIDER=hash`（仅演示，检索质量弱，不得用于论文实验）。

使用在线向量模型且原生维度超过 2000（pgvector HNSW 上限）时，开启 `EMBEDDING_TRUNCATE=true`，
系统会把返回向量截断到 `EMBEDDING_DIM` 并重新归一化。

**更换 Embedding 模型/维度**：`EMBEDDING_DIM` 决定数据库向量列维度。更换后需先改好 `.env` 再执行 `python -m scripts.reset_vector_dim --yes` 并重启后端，或删库重建后重新上传文档。

## 5. 对话模型
安装 Ollama 后，可以拉取一个适合本机资源的模型，例如：
```powershell
ollama pull qwen2.5:7b
```
7B 模型对内存和显存有要求。如果电脑资源有限，先选择更小的模型。

**优先级**：数据库中「启用中」的模型配置 > `.env` 里的 `LLM_PROVIDER`。也就是说，只要在网页「模型设置」里启用了一套配置，`.env` 的值就不会生效。

## 6. 支持的文档格式
PDF、DOCX、DOC、XLSX、XLS、PPTX、PPT、TXT、LOG、MD、CSV、JSON、HTML，以及 PNG/JPG/JPEG/BMP/TIF/TIFF/WEBP 图片。
- 扫描版 PDF 与图片走本地 OCR（RapidOCR），分块会标记 `source=ocr` 并记录平均置信度
- `.doc/.xls/.ppt` 需要本机安装 LibreOffice

## 7. 检索说明
- 三种模式：`vector`（向量）、`keyword`（关键词）、`hybrid`（RRF 融合，默认）
- 关键词检索使用中文二元组 + `simple` tsvector；**文件名会一并写入检索文本**，因此「我的专利」这类指代文件名的问题也能召回
- 覆盖率阈值 `KEYWORD_MIN_COVERAGE` 只统计有效词元（剔除含虚词字符的跨词二元组），避免短查询被阈值误杀
- 统计「近 7 天」按 `STATS_TIMEZONE`（默认 `Asia/Shanghai`）归并，由数据库换算

## 8. 端口与地址（改端口看这里）

端口统一在 `.env` 里配置，改一处即可，不要再去改脚本：

| 变量 | 作用 | 默认 |
|---|---|---|
| `DB_PORT` | 数据库端口（`start.ps1` 探活用；同时要改 `DATABASE_URL` 里的端口与 `docker-compose.yml` 的映射） | 5432 |
| `BACKEND_PORT` | 后端 uvicorn 监听端口；前端代理目标由 `vite.config.ts` 自动读取 | 8000 |
| `FRONTEND_PORT` | 前端开发服务器端口；改它要同步改 `CORS_ORIGINS` | 5173 |

读取方：`start.ps1`（读 `.env`）、`frontend/vite.config.ts`（读根目录 `.env`，可用 `VITE_PORT` / `VITE_API_TARGET` 单独覆盖）、`backend/app/core/config.py`（`DATABASE_URL`、`CORS_ORIGINS`、`OLLAMA_BASE_URL` 等）。
Ollama 默认地址 `http://localhost:11434`，在 `.env` 的 `OLLAMA_BASE_URL` 里改。

## 重要安全说明
- 不要把真实 API Key 提交到 Git；`.env` 已加入 `.gitignore`。
- 交付包不应包含 `.env`、`pgdata/`、`backup.sql` 与任何口令文件。
- 当前数据库密码仅用于本地开发，正式部署前必须更换。
- `/health/system` 仅管理员可访问，强制刷新有频率限制。
- 文档上传、解析、知识库检索与 RAG 问答已在阶段三、四实现；阶段五加入混合检索、统计、管理后台与回答反馈；
  阶段六加入 OCR、Office 扩展与检索修复。当前验证状态见 `docs/VALIDATION_LOG.md`。
