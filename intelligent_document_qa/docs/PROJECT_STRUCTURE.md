# 项目结构（PROJECT_STRUCTURE）

> 依据 `git ls-files`（HEAD = `958df26`）和各阶段实际写入的代码整理。表字段来自 `backend/app/models/*.py` 与 `backend/alembic/versions/*.py`。

## 1. 目录结构

```
intelligent_document_qa/
├─ .env.example                  配置模板（真实 .env 不入库）
├─ .gitignore  README.md  docker-compose.yml
├─ database/init/001_extensions.sql      首次初始化时启用 pgvector
├─ storage/uploads/.gitkeep              上传文件目录（运行时按 用户ID/知识库ID/随机名 存放）
├─ docs/
│  ├─ PROJECT_MASTER.md  CURRENT_STATUS.md  PROJECT_STRUCTURE.md  NEXT_TASKS.md   ← 本交接档案
│  └─ phases/PHASE_2.md … PHASE_5.md                                               ← 各阶段说明
├─ backend/
│  ├─ alembic.ini  alembic/(env.py, script.py.mako, versions/0001~0004)
│  ├─ requirements.txt  requirements-dev.txt  pytest.ini
│  ├─ app/
│  │  ├─ main.py                     应用入口、路由注册、启动恢复、/health
│  │  ├─ db.py                       engine / SessionLocal / Base / get_db / 健康检查
│  │  ├─ core/   config.py security.py ratelimit.py crypto.py
│  │  ├─ models/ user.py knowledge.py chat.py system.py
│  │  ├─ schemas/ auth.py knowledge.py chat.py
│  │  ├─ api/    deps.py auth.py admin.py knowledge_bases.py documents.py chat.py models.py stats.py
│  │  ├─ services/ audit.py storage.py ingestion.py retrieval.py rag.py stats.py
│  │  └─ ai/     parsers.py cleaning.py chunking.py embeddings.py tokenize.py fusion.py rerank.py prompts.py
│  │             llm/ base.py openai_compat.py ollama.py fake.py factory.py
│  ├─ scripts/  create_admin.py reset_vector_dim.py
│  └─ tests/
│     ├─ unit/  helpers.py test_security.py test_cleaning_chunking.py test_parsers.py
│     │         test_embeddings.py test_llm_prompts_crypto.py test_tokenize_fusion.py   （无需数据库）
│     └─ api/   conftest.py test_auth.py test_migrations.py test_documents.py
│               test_chat.py test_models.py test_hybrid.py test_stats_admin.py          （需要 PostgreSQL）
└─ frontend/
   ├─ index.html package.json tsconfig.json vite.config.ts
   └─ src/ main.tsx App.tsx style.css utils.ts
      ├─ api/    client.ts（fetch 封装/令牌/错误）sse.ts（POST+SSE 解析）types.ts
      ├─ auth/   AuthContext.tsx
      ├─ hooks/  useHashRoute.ts
      ├─ components/ Modal.tsx
      └─ pages/  Dashboard AuthPage KnowledgePage DocumentsPage ChatPage ModelsPage AdminPage（.tsx）
```

## 2. 主要文件职责

**后端 core / db**
- `core/config.py`：全部配置（Pydantic Settings）；按项目根目录解析 `.env` 与相对路径。
- `core/security.py`：scrypt 密码哈希、JWT 生成与校验。`core/ratelimit.py`：登录失败限流（内存）。`core/crypto.py`：API Key 加解密与掩码。

**后端 api（路由）**
| 文件 | 路由前缀 / 主要接口 |
|---|---|
| `auth.py` | `/api/auth`：register、login、token（Swagger 表单）、me、logout、change-password |
| `admin.py` | `/api/admin/users`（列表/搜索、PATCH 角色·启用·重置密码） |
| `knowledge_bases.py` | `/api/knowledge-bases`：CRUD（含文档/分块计数） |
| `documents.py` | 知识库下上传与列表；`/api/documents/{id}`：详情、download、delete、reindex、chunks |
| `chat.py` | `/api/chat`、`/api/chat/stream`（SSE）、`/api/retrieval/search`、`/api/conversations`（列表/详情/重命名/删除）、`/api/messages/{id}/feedback` |
| `models.py` | `/api/models`：active、embedding、embedding/test、配置 CRUD、activate、deactivate、test、test-env |
| `stats.py` | `/api/stats/me`、`/api/admin/{stats,logs,system}` |
| `deps.py` | `get_current_user`、`require_admin`、`get_owned_kb`、`get_owned_document`（资源级权限） |

**后端 services / ai**
- `services/storage.py`：上传校验、流式落盘、路径安全、清理。`ingestion.py`：线程池入库流水线与启动恢复。
- `services/retrieval.py`：向量/关键词/混合检索（权限条件写在 SQL 内）。`rag.py`：问答事件生成器 `chat_events()`（meta/sources/token/done/error）。`stats.py`：统计聚合。`audit.py`：审计日志（自动脱敏）。
- `ai/parsers.py`→`cleaning.py`→`chunking.py`→`embeddings.py`：入库各步骤。`tokenize.py`/`fusion.py`/`rerank.py`：关键词、RRF、重排序。`prompts.py`：提示词与上下文拼装。`llm/`：统一 Provider 接口与三种实现、`factory.resolve_provider()`。

## 3. 前后端模块关系

| 前端页面 | 调用的后端接口 |
|---|---|
| `AuthPage` / `AuthContext` | `/api/auth/register|login|me|logout` |
| `Dashboard` | `/api/stats/me`、`/api/models/active`、`/health`、`/health/db` |
| `KnowledgePage` | `/api/knowledge-bases`（CRUD） |
| `DocumentsPage` | 上传/列表/下载/重新索引/删除/分块（处理中每 2 秒轮询状态） |
| `ChatPage` | `/api/chat/stream`（经 `sse.ts`）、`/api/conversations*`、`/api/messages/{id}/feedback` |
| `ModelsPage` | `/api/models*`（写操作仅管理员） |
| `AdminPage`（仅管理员可见） | `/api/admin/stats|users|logs|system` |

- 前端通过 Vite 开发服务器代理访问后端 `/api`、`/health`（代理目标地址待确认，见 `vite.config.ts`）；令牌存 `localStorage`（键 `iqa_token`），401 时触发 `auth:logout` 事件；路由为 hash 路由（如 `#/chat`），无路由库。

## 4. 数据库结构（PostgreSQL 16 + pgvector）

| 表 | 主要字段 | 约束 / 索引 |
|---|---|---|
| `users` | id, username, email, password_hash, role, is_active, token_version, created_at, updated_at, last_login_at | username 唯一索引；email 唯一 |
| `knowledge_bases` | id, owner_id→users(CASCADE), name, description, created_at, updated_at | (owner_id,name) 唯一；owner_id 索引 |
| `operation_logs` | id(bigint), user_id→users(SET NULL), username, action, resource_type, resource_id, success, detail(JSONB), ip, created_at | user_id/action/created_at 索引 |
| `documents` | id, knowledge_base_id→kb(CASCADE), uploader_id→users(SET NULL), filename, file_path, mime_type, file_size, checksum(sha256), status(pending/processing/completed/failed), error_message, page_count, char_count, chunk_count, created_at, updated_at, processed_at | (knowledge_base_id,checksum) 唯一；kb_id、status 索引 |
| `document_chunks` | id, document_id→documents(CASCADE), chunk_index, content, char_count, page_number, metadata(JSONB: page_end, heading), embedding **vector(EMBEDDING_DIM)**, created_at, search_text, search_tsv(生成列) | (document_id,chunk_index) 唯一；document_id 索引；**HNSW**(embedding, cosine, m=16, ef_construction=64)；**GIN**(search_tsv) |
| `conversations` | id, user_id→users(CASCADE), knowledge_base_id→kb(SET NULL), title, created_at, updated_at | user_id 索引 |
| `messages` | id, conversation_id→conversations(CASCADE), role, content, status(ok/error/stopped), model_name, metadata(JSONB: 各阶段耗时、top_k、threshold、mode 等), created_at | conversation_id、created_at 索引 |
| `message_sources` | id, message_id→messages(CASCADE), chunk_id→chunks(SET NULL), document_id→documents(SET NULL), rank, relevance_score, filename, page_number, snippet | message_id 索引 |
| `model_configs` | id, name, provider(openai/ollama/fake), base_url, model_name, api_key_encrypted, temperature, max_tokens, is_active, created_at, updated_at | 部分唯一索引：同时最多一个 is_active |
| `message_feedback` | id, message_id→messages(CASCADE), user_id→users(CASCADE), rating(±1), comment, created_at | (message_id,user_id) 唯一 |

**迁移文件**（`backend/alembic/versions/`，手写，均未在真实库执行过）

| 版本 | 内容 |
|---|---|
| `0001_users_and_knowledge_bases` | `CREATE EXTENSION IF NOT EXISTS vector`；users、knowledge_bases、operation_logs |
| `0002_documents_and_chunks` | documents、document_chunks（向量维度取自当时的 `EMBEDDING_DIM`，限制 1–2000）、HNSW 索引 |
| `0003_chat_and_model_configs` | conversations、messages、message_sources、model_configs |
| `0004_hybrid_search_and_feedback` | `search_text`、生成列 `search_tsv`、GIN 索引、已有分块回填；message_feedback |

## 5. 关键代码入口

| 想了解… | 从这里开始 |
|---|---|
| 应用如何启动 | `backend/app/main.py`（lifespan、路由注册） |
| 认证与权限 | `api/deps.py` → `core/security.py` |
| 文档如何变成可检索数据 | `services/ingestion.py: process_document()` |
| 一次问答的全流程 | `api/chat.py` → `services/rag.py: chat_events()` → `services/retrieval.py: retrieve()` → `ai/llm/factory.py: resolve_provider()` |
| 模型如何切换 | `ai/llm/factory.py`、`api/models.py` |
| 配置项 | `core/config.py`、`.env.example` |
| 前端入口 | `frontend/src/main.tsx` → `App.tsx`（导航与页面装配）；流式问答 `pages/ChatPage.tsx` + `api/sse.ts` |
| 测试夹具 | `backend/tests/api/conftest.py`（测试库重建、迁移、清表、用户夹具） |
