# 阶段三：文档与知识库

## 目标
知识库完整 CRUD；文件上传与安全校验；PDF/DOCX/TXT/MD 解析；清洗与切片；Embedding 与 pgvector 入库；处理状态、失败重试、索引重建。

## 新增/修改文件
- 模型与迁移：`models/knowledge.py`（Document、DocumentChunk + HNSW 索引）、`alembic/versions/0002_*.py`
- AI 层：`ai/parsers.py`、`ai/cleaning.py`、`ai/chunking.py`、`ai/embeddings.py`
- 服务：`services/storage.py`（落盘与校验）、`services/ingestion.py`（线程池入库流水线、启动恢复）
- 接口：`api/knowledge_bases.py`（补全 PUT/DELETE + 文档/分块计数）、`api/documents.py`
- 前端：`pages/KnowledgePage.tsx`、`pages/DocumentsPage.tsx`、`components/Modal.tsx`，仪表盘显示真实知识库/文档数量
- 测试：`tests/unit/test_{parsers,cleaning_chunking,embeddings}.py`、`tests/api/test_documents.py`

## 关键设计
- **上传安全**：扩展名白名单；磁盘文件名由系统生成（`用户/知识库/uuid.ext`），原始文件名只存库用于展示并去除路径与控制字符；流式写入并实时限制大小（超限 413 并删除半成品）；文件头魔数校验；sha256 去重（同知识库）；读取时再次校验路径在上传根目录内。
- **异步入库**：上传即返回 `pending`，由 `ThreadPoolExecutor` 处理（`INGEST_WORKERS`）。进程重启时 `processing` 复位为 `pending` 并重新提交。
- **一致性**：向量全部算完后，才在同一事务内“删旧块、写新块、改状态”；任何失败回滚并置 `failed`、清空分块、记录原因。删除文档/知识库先提交数据库（外键级联），再清理磁盘文件。
- **切片**：段落优先 → 句子 → 硬切；相邻块按整句重叠；PDF 保留页码，DOCX/Markdown 保留标题（并拼到块首增强检索语义）；PDF 额外去页眉页脚/页码并合并硬换行。
- **Embedding**：统一接口，支持 ollama / openai 兼容 / sentence_transformers / hash。维度不一致时给出可操作的报错。
- 与阶段二的差异：`KnowledgeBaseOut` 增加 `document_count`、`chunk_count`（有默认值，向后兼容）。

## 运行
```powershell
ollama pull bge-m3          # 或 .env 里设 EMBEDDING_PROVIDER=hash 做离线演示
cd backend; alembic upgrade head; uvicorn app.main:app --reload
cd frontend; npm run dev
```
注意：迁移 0002 按当时的 `EMBEDDING_DIM` 建列。

## 测试
```powershell
cd backend; pytest tests/unit     # 无需数据库
pytest                            # 需要 docker compose up -d db
```
API 测试覆盖：上传各格式、非法类型/伪造文件头/空文件/超限、路径穿越文件名、重复内容、解析失败状态、重建索引无残留、删除级联与文件清理、下载内容一致、跨用户越权（8 个接口全部 404）。

## 验收标准
- [ ] 创建知识库并上传 PDF/DOCX/TXT，状态从“待处理”变“成功”
- [ ] 文档“分块”弹窗可见文本块与“向量 N 维”
- [ ] 损坏 PDF 显示“失败”及原因，可点“重新索引”
- [ ] 删除文档/知识库后，数据库无残留分块、磁盘无残留文件
- [ ] 他人无法访问你的文档（404）

## 风险
- 扫描版 PDF 无 OCR，会失败并提示。
- 进程内线程池：重启后靠启动恢复补偿，不是持久化队列。
- 更换 Embedding 维度需重建向量列（阶段五提供脚本）。
