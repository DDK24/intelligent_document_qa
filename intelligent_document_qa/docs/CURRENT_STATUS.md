# 当前状态（CURRENT_STATUS）

> 状态快照：2026-12-08。依据：本仓库 Git 历史与文件、开发过程中实际执行过的命令与输出。**“已编写”不等于“已验证”**，请以本文档的“已验证 / 未验证”划分为准。

## 1. Git 与备份

| 项目 | 值 |
|---|---|
| 原始备份分支 | `main` |
| 当前独立开发副本分支 | `phase5-validation`（从备份 HEAD `958df26` 创建） |
| 最近一次提交 | `958df26` phase 5: hybrid retrieval, stats, admin console, feedback |
| 标签 | `phase1`（阶段一基线）、`phase2`、`phase3`、`phase4`、`phase5` |
| 提交历史 | `4a43683` phase-1 baseline → `41c4b77` phase 2 → `58cc315` phase 3 → `a7f72a6` phase 4 → `958df26` phase 5 |
| 原始备份工作区 | 生成交接文档前为干净；四份交接文档在原始打包时尚未提交 |
| 历史 Phase 5 备份 | `intelligent_document_qa_phase5_backup.zip`，471,627 字节，SHA-256 `7c11baa8fb1f51c5b75a2cbd9471c105271720c6c17a13d139ddb019aa822383` |
| 当前完整资料包 | `intelligent_document_qa_final_all.zip`，SHA-256 `5aead0a9362bc4106962d18c115e099f95016d31ae891e13cdf13205f371bc33`；含 `.git`、四份交接文档、论文初稿、规划文档与 Phase 1 ZIP；ZIP 完整性及 `git fsck` 复核通过 |
| 备份范围注意 | 当前完整资料包已包含四份交接文档；本次开发在独立解压副本的 `phase5-validation` 分支进行，原始 ZIP 保持不变 |

## 2. 阶段完成情况（以“代码已写完并提交”为口径）

| 阶段 | 内容 | 代码 | 文档 | 真实环境验证 |
|---|---|---|---|---|
| 一 | 工程骨架（用户已完成，来自上传的 zip） | 完成 | README | 用户侧自行验证（本沙箱未复验） |
| 二 | 用户系统、Alembic、JWT、权限隔离、登录页；修复阶段一遗留问题 | 完成 | `docs/phases/PHASE_2.md` | **未验证** |
| 三 | 知识库 CRUD、文档上传/解析/分块/向量化/索引、前端知识库与文档页 | 完成 | `PHASE_3.md` | **未验证** |
| 四 | 向量检索、SSE 流式问答、双模型、模型设置页、引用来源 | 完成 | `PHASE_4.md` | **未验证** |
| 五 | 混合检索、重排序（可选）、统计、管理后台、操作日志、反馈 | 完成 | `PHASE_5.md` | **未验证** |
| 六 | 测试体系完善、实验、部署文档、图表、论文与答辩材料 | **未开始** | — | — |

阶段二修复的阶段一遗留问题：`001_extensions.sql` 末尾字面量 `\n`（会被 psql 当非法元命令）；`.env`/上传目录依赖启动目录；CORS 写死；`/health/db` 增加 `pgvector` 字段（原字段保留）。

## 3. 第五阶段具体实现内容

- **关键词检索**：`ai/tokenize.py`（中文字二元组、英文数字按词、单个汉字丢弃，非 ASCII 词元编码为 `x`+码点）；`document_chunks.search_text` + 数据库生成列 `search_tsv`（`simple`）+ GIN 索引；迁移 `0004` 含已有分块回填。
- **混合检索**：`services/retrieval.py` 支持 `vector | keyword | hybrid`；`ai/fusion.py` 的 RRF；关键词命中的查询词覆盖率过滤（`KEYWORD_MIN_COVERAGE`，默认 0.3）；接口 `POST /api/retrieval/search` 与聊天请求均可传 `mode`。
- **重排序**：`ai/rerank.py`（`RERANKER=cross_encoder`，默认关闭，依赖 sentence-transformers）。
- **统计与管理**：`services/stats.py`、`api/stats.py`：`/api/stats/me`、`/api/admin/stats`（用户/知识库/文档状态/解析成功率/近 7 天问答/延迟 avg·p50·p95/反馈/最近失败）、`/api/admin/logs`（按操作类型、结果、用户名过滤，分页）、`/api/admin/system`。
- **反馈**：`message_feedback` 表与 `POST /api/messages/{id}/feedback`（每人每条一评，可覆盖；只能评价自己会话里的 AI 回答）。
- **脚本**：`scripts/reset_vector_dim.py`（更换向量维度）。
- **前端**：`AdminPage.tsx`（统计/用户/日志/系统）、仪表盘接入 `/api/stats/me`、问答页检索方式选择与反馈按钮。
- **测试代码**：`tests/unit/test_tokenize_fusion.py`、`tests/api/test_hybrid.py`、`tests/api/test_stats_admin.py`。
- **环境与文档**：`.env.example` 已加入检索增强配置项；README 进度更新为阶段五；`docs/phases/PHASE_5.md` 已写。

## 4. 已通过的测试（仅限沙箱内的纯逻辑单元测试）

- **结果**：`python -m unittest discover -s tests/unit -t .` → `Ran 80 tests ... OK`（阶段五最后一次运行，在“丢弃单个汉字词元”修正之后）。
- **覆盖模块**：密码哈希与 JWT、登录限流、文本清洗与重排段落、分块、文档解析（TXT/MD/DOCX/PDF）、上传辅助函数、Embedding 提供方（哈希向量；Ollama/OpenAI 用假客户端）、LLM 提供方（SSE/NDJSON 解析、错误信息，假客户端）、提示词、API Key 加密、分词与 RRF。
- **运行条件的限制（务必注意）**：
  - 沙箱 Python 3.12.3，目标环境为 3.11（代码未使用 3.12 专有语法，但 3.11 下**未实际运行**）。
  - 沙箱没有安装 `pydantic-settings` 和 `httpx`，运行时用了**仅存在于沙箱 `/tmp` 的最小替身模块**（不在仓库中）。真实依赖下的行为未验证。
  - 沙箱没有 PyMuPDF：PDF 解析测试走的是 **pypdf 回退路径**，使用测试内生成的最小 PDF；PyMuPDF 路径未测。
  - 测试数据均为测试代码内自造的样例，不是实验数据。

## 5. 尚未进行真实环境验证的内容（全部“待验证”）

1. **后端 API 测试从未执行**：`tests/api/` 下 7 个文件（auth、migrations、documents、chat、models、hybrid、stats_admin）已编写，沙箱无 PostgreSQL/FastAPI，仅做过 `compileall` 语法编译。
2. **Alembic 迁移 0001–0004** 在真实 PostgreSQL 上从未执行（含 pgvector 列、HNSW 索引、生成列、GIN 索引、部分唯一索引、回填逻辑）。
3. **前端**：未执行 `npm install` / `npm run build` / 浏览器运行；只做过 TypeScript 语法转译检查，以及用自写的 React 类型桩（并关闭 `noImplicitAny`）做过类型检查，仅剩一个由桩类型造成的 `key` 属性报错（真实 `@types/react` 下应不存在，待确认）。
4. **真实模型调用**：Ollama 对话与向量化、OpenAI 兼容在线 API、`sentence_transformers`、`cross_encoder` 重排序均未真实调用。
5. **SSE 流式在浏览器中的表现**、停止按钮保存已生成内容（`stopped`）的行为。
6. **文档解析的真实文件效果**（真实中文 PDF/DOCX 的版式、PyMuPDF 路径、扫描件失败提示）。
7. `scripts/create_admin.py`、`scripts/reset_vector_dim.py` 运行效果；`docker compose` 启动与 `001_extensions.sql` 修复后的初始化。
8. **所有性能与检索质量指标**：没有任何实测数据。`SIMILARITY_THRESHOLD=0.30`、`CHUNK_SIZE=500`、`CHUNK_OVERLAP=80`、`KEYWORD_MIN_COVERAGE=0.3`、`RRF_K=60` 均为未经实验校准的初始值。

## 6. 2026-12-08 独立备份复核与验证记录

本次复核基于 `intelligent_document_qa_final_all.zip` 的独立解压副本；原始 ZIP 未修改。

- ZIP SHA-256：`5aead0a9362bc4106962d18c115e099f95016d31ae891e13cdf13205f371bc33`，与打包报告一致。
- `ZipFile.testzip()`：通过；Git HEAD、`main` 分支、`phase1`–`phase5` 标签均保留；工作区原始状态仅有四份未跟踪交接文档。
- 环境：Python 3.13.5、Node.js 22.16.0、npm 10.9.2；当前执行环境没有 Docker、PostgreSQL 客户端或 PostgreSQL 服务。
- `python -m compileall -q app scripts tests`：通过。
- `python -m unittest discover -s tests/unit -t .`：80 项通过（0.707 秒）。本次执行环境使用已安装的实际 Python 包；但 Python 版本为 3.13.5，并非项目目标环境 3.11/3.12，因此仍需在目标环境复验。
- 初次复测发现 PyJWT 对短密钥给出 `InsecureKeyLengthWarning`。已在后续提交中将开发默认密钥占位值和错误签名测试密钥调整为至少 32 字节；调整后再次运行 80 项单元测试，全部通过且不再出现该警告。
- `npm install --no-audit --no-fund` 未能在当前执行环境完成（命令超时）；`npm install --offline` 明确失败，原因是 npm 缓存没有 `@types/react` 元数据/包。故前端构建仍未验证，不能将其记为代码构建失败。
- Docker/PostgreSQL 不可用，因此本次没有执行 Alembic 在线迁移或 API 测试，也没有连接真实模型。

以上是本次独立执行记录，不替代 Windows 目标环境中的完整验收。

## 7. 2026-12-08 后续验证补充

详见 `docs/VALIDATION_LOG.md`。在当前独立工作副本中再次执行：

- `python -m compileall -q app scripts tests`：通过。
- `python -m unittest discover -s tests/unit -t . -v`：80 项通过。
- `python -m pytest tests/unit -q`：80 项通过。
- Alembic `0001`–`0004` 的 revision 链静态检查连续；未连接数据库，未执行迁移。
- 当前容器没有 Docker、`psql`、`psycopg`、`pgvector`；61 个 API 测试未执行。
- `npm install --no-audit --no-fund` 超时，未生成 `node_modules` 或 lockfile；前端构建仍未验证。

本轮环境为 Python 3.13.5，不能替代目标 Python 3.11/3.12 环境验收。

## 7. 已知问题与风险

- **验证风险**：上面第 5 节的内容很可能含有只有真实环境才暴露的错误（尤其是 SQL 方言细节、迁移与模型是否一致、前端类型）。建议先跑通再进入第六阶段。
- API 测试用哈希向量（256 维）；测试里对“相关性排序”的断言依赖哈希向量的表现，**可能需要在真实运行后调整**（待确认）。
- 统计的“近 7 天”按 UTC 日期归并；若数据库会话时区不是 UTC，边界附近可能错位（待确认）。
- 登录限流在进程内存中，多进程部署各自计数；JWT 存 `localStorage`，有 XSS 窃取风险（本系统不渲染不可信 HTML，演示可接受）。
- 入库线程池非持久化；服务重启靠启动恢复。
- 关键词检索为二元组 + `ts_rank_cd`，无词级分词、非 BM25；大语料下精度有限。
- HNSW 在带过滤条件时可能返回少于 top_k 条（小库顺序扫描不受影响）。
- 管理员可配置任意在线模型地址（含内网地址），属于受信管理员能力，未做 SSRF 限制。
- 更换 Embedding 维度需 `reset_vector_dim.py`（未实测）；`EMBEDDING_PROVIDER=hash` 仅供演示，不可用于论文实验。
- 阶段一遗留：`/health/db` 出错时仍返回 HTTP 200（仅 JSON 里 `status=error`），保持兼容未改。
- 论文初稿尚未与实现同步（差异清单见 `NEXT_TASKS.md`）。
- OCR 已实现（RapidOCR，扫描版 PDF 与图片）；识别准确率尚未评估。

## 8. 2026-12-16 更新

> 快照日期：2026-12-16。本节记录阶段六已落地的内容与验证结果，验证明细见 `VALIDATION_LOG.md`。

### 已提交

| 提交 | 内容 |
|---|---|
| `167f522` | phase 6 wip：OCR、Office 全家桶解析、图片上传、`/health/system`、设置页运行状态 |
| 本轮修复提交 | 测试夹具与断言修复、统计时区、关键词检索（文件名 + 有效词元）、健康检查鉴权与限频、迁移 0005 |

### 已修复的问题

- 接口测试由 35/61 失败变为 **153 项全部通过**（单元 85 + 接口 68）；
- 关键词检索漏召回：文件名写入检索文本（迁移 0005 回填），覆盖率只统计有效词元，实测同一查询由 0 条变为 20 条；
- 统计「近 7 天」改由数据库按 `STATS_TIMEZONE` 换算，消除跨日错位；
- 非法角色统一为 422 口径；`/health/system` 改为仅管理员可访问并限频；
- `/health/system` 的 GET 改为只读（不触发远程探测），强制探测拆到 `POST /health/system/refresh`；
- `/health/db` 在数据库不可用时返回 503；
- 端口集中到 `.env`（`DB_PORT` / `BACKEND_PORT` / `FRONTEND_PORT`），`start.ps1` 与 `frontend/vite.config.ts` 共用这一份配置；
- 交付包不再包含 `.env`、`pgdata/`、`backup.sql` 与口令文件（见 `.gitignore` 与重新打包说明）。

### 新增能力

- OCR（RapidOCR，本地离线）：扫描版 PDF 与图片；分块记录 `source=ocr` 与平均置信度；
- 文件白名单扩展到 20 余种扩展名，含 `.doc/.xls/.ppt`（LibreOffice 转换）、`.xlsx/.pptx`、`.log/.csv/.json/.html` 与常见图片；
- 设置页「运行状态」（管理员）汇总后端、数据库、pgvector、OCR、向量化、对话模型、存储与 LibreOffice 状态。

### 仍需完成

- 阶段 B：真实语料与标注问题集、检索评估脚本、性能脚本、参数校准、向量截断影响实验；
- 阶段 C/D：论文图表与章节、接口设计章、论文与实现冲突修订、按学校模板定稿；
- 浏览器端到端验证、Ollama 本地模型路径验证、OCR 准确率评估、并发与性能压测。
