# 阶段四：RAG 与双模型

## 目标
向量检索；Prompt 模板；在线 API 与 Ollama 两个 Provider；模型配置切换；多轮、流式问答；引用来源；模型不可用时清晰报错；用户间检索隔离。

## 新增/修改文件
- 模型与迁移：`models/chat.py`（Conversation/Message/MessageSource）、`models/system.py`（+ModelConfig）、`alembic/versions/0003_*.py`
- 模型接入：`ai/llm/{base,openai_compat,ollama,fake,factory}.py`、`core/crypto.py`（API Key 加密）
- RAG：`ai/prompts.py`、`services/retrieval.py`、`services/rag.py`
- 接口：`api/chat.py`（问答、SSE、会话、检索调试）、`api/models.py`（模型配置）
- 前端：`pages/ChatPage.tsx`、`pages/ModelsPage.tsx`、`api/sse.ts`
- 测试：`tests/unit/test_llm_prompts_crypto.py`、`tests/api/test_chat.py`、`tests/api/test_models.py`

## 关键设计
- **统一接口**：`LLMProvider.chat / stream_chat`，RAG 只依赖接口。与规划文档的示意接口相比，这里用**同步**实现（FastAPI 在线程池里执行；配合同步 SQLAlchemy 更简单、更易测试），方法名一致。
- **切换不改业务代码**：`resolve_provider(db)` 优先使用数据库中启用的 `model_configs`，否则回退 `.env`。管理员在“模型设置”页保存/启用/测试即可切换；`.env` 默认配置也可测试。
- **API Key**：Fernet 加密存库（密钥由 `SECRET_KEY` 派生），接口只返回 `****末四位`，日志与审计不含密钥；更换 `SECRET_KEY` 后旧密钥无法解密，会提示重新填写。
- **检索隔离**：`owner_id` 条件写在检索 SQL 内；管理员也无法检索他人知识库。
- **证据不足**：没有超过阈值的片段时不调用大模型，直接返回“无法确认”，避免编造。Prompt 同样要求证据不足时拒答、只用 `[编号]` 引用、忽略资料里的指令（防提示注入）。
- **流式协议（SSE）**：`meta → sources → token* → done`，失败为 `error`。流式生成器使用独立数据库会话，避免框架提前关闭请求会话。客户端点“停止”会保存已生成的部分（`status=stopped`）。
- **引用快照**：`message_sources` 保存文件名/页码/摘要，重建索引或删除文档后历史引用仍可展示（`chunk_id` 置空）。与论文初稿的字段相比多了这些快照列。
- 多轮：携带最近 `HISTORY_TURNS` 轮（仅 `status=ok`）；追问很短时把上一问拼进检索语句做简单指代补全。
- 每条回答记录 `retrieval_ms / first_token_ms / llm_ms / total_ms`，阶段五用于统计。

## 运行
```powershell
cd backend; alembic upgrade head
# 方式一：本地模型
ollama pull qwen2.5:7b      # 机器配置有限就换更小的模型，并同步修改 OLLAMA_MODEL
# 方式二：在线 API：以管理员登录 → 模型设置 → 新增配置（类型选在线 API，填地址/模型/Key）→ 测试 → 启用
# 方式三：只想演示流程：模型设置里新增“演示模式”配置，或 .env 设 LLM_PROVIDER=fake
```

## 测试
```powershell
pytest tests/unit
pytest tests/api/test_chat.py tests/api/test_models.py
```
覆盖：Provider 的请求格式、SSE/NDJSON 解析、HTTP 错误提示且不泄露密钥、Prompt 编号与预算截断、加密往返；问答带来源并落库、证据不足不出来源、多轮复用会话、流式事件顺序与落库一致、跨用户 404（问答/检索/会话）、重建索引后引用快照仍在、模型切换后下一次问答立即生效、模型不可用返回 502 且记录日志。

## 验收标准
- [ ] 上传文档后在“智能问答”提问，回答下方可展开引用来源（文件名、页码、相似度）
- [ ] 问知识库里没有的内容，得到“无法确认”且无来源
- [ ] “模型设置”中切换 Ollama / 在线 API / 演示模式，下一条回答显示新的模型名
- [ ] 停掉 Ollama 后提问，页面提示“无法连接 Ollama…”
- [ ] 用户 B 看不到、也检索不到用户 A 的内容

## 风险
- 不同在线服务对 OpenAI 协议的兼容程度不同，需实测；本阶段仅在假客户端下验证了协议解析。
- `SIMILARITY_THRESHOLD` 依赖 Embedding 模型，默认值需要用阶段六的实验校准。
- 7B 本地模型在无显卡的机器上可能很慢，可换更小模型。
