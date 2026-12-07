# 基于大语言模型的智能文档管理与知识问答系统

当前进度：阶段四（RAG 问答与双模型）已完成：向量检索、流式问答、引用来源、在线 API/Ollama 切换。各阶段详情见 `docs/phases/`。

## 技术栈
- 前端：React + TypeScript + Vite
- 后端：FastAPI
- 数据库：PostgreSQL + pgvector
- 模型接入规划：OpenAI-compatible API / Ollama

## 环境要求
- Windows 10/11
- Python 3.11 或 3.12
- Node.js LTS
- Git
- Docker Desktop（用于启动 PostgreSQL）

## 1. 启动数据库
在项目根目录运行：
```powershell
docker compose up -d db
docker compose ps
```

## 2. 配置后端
```powershell
cd backend
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item ..\.env.example ..\.env
alembic upgrade head          # 建表（阶段二起必须执行）
uvicorn app.main:app --reload
```
创建管理员账号（可选，用于访问管理接口）：
```powershell
python -m scripts.create_admin --username admin --password "Admin12345"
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
健康检查：http://127.0.0.1:8000/health

## 3. 启动前端
另开一个 PowerShell 窗口：
```powershell
cd frontend
npm install
npm run dev
```
前端地址：http://localhost:5173

## 4. Embedding 模型（阶段三起必需）
默认使用 Ollama 的 bge-m3（1024 维）：
```powershell
ollama pull bge-m3
```
没有 Ollama 时可在 `.env` 设置 `EMBEDDING_PROVIDER=hash`（仅演示，检索质量弱）。
**更换 Embedding 模型/维度**：`EMBEDDING_DIM` 决定数据库向量列维度。更换后需 `python -m scripts.reset_vector_dim`（阶段五提供），或删库重建后重新上传文档。

## 5. Ollama（对话模型）
安装 Ollama 后，可以拉取一个适合本机资源的模型，例如：
```powershell
ollama pull qwen2.5:7b
```
7B 模型对内存和显存有要求。如果电脑资源有限，先选择更小的模型；本阶段不要求下载模型。

## 重要安全说明
- 不要把真实 API Key 提交到 Git。
- `.env` 已加入 `.gitignore`。
- 当前数据库密码仅用于本地开发，正式部署前必须更换。
- 文档上传与 RAG 功能将在阶段三、四加入。
