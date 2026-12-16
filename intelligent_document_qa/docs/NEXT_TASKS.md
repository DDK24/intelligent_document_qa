# 后续任务（NEXT_TASKS）

> 依据：`PROJECT_PLAN`（阶段六定义）、论文初稿《基于大语言模型的智能文档管理与知识问答系统设计与实现_论文初稿.md》（原文件扩展名为 .docx，实际是 Markdown 文本，已更正）、当前仓库实现。
> 原则：不把未实测的功能写成已验证；不虚构实验数据；论文描述必须与最终实现一致。

## 1. 第五阶段剩余验证任务（必须在用户本机/真实环境完成）

> 2026-12-08 后续复测：Python 3.13.5 下 `compileall` 通过，pytest 单元测试 80/80 通过；Alembic 链静态检查连续。Docker/psql 不可用，API 测试与迁移仍未执行；npm 安装超时，前端构建仍未验证。详见 `docs/VALIDATION_LOG.md`。

按顺序执行；每一步的报错请原样记录，先定位原因再修复。以下命令均为**待执行**，结果待填写。2026-12-08 的独立沙箱复核已重新运行 80 个单元测试并通过，但该环境为 Python 3.13.5，且没有 Docker/PostgreSQL；前端 npm 依赖安装因网络/缓存限制未完成。详见 `CURRENT_STATUS.md`。

| # | 任务 | 命令 / 做法 | 通过标准 | 结果 |
|---|---|---|---|---|
| 1 | 记录环境版本 | `python --version; node --version; docker --version; ollama --version` | 记下实际版本（论文 7.1 需要） | 待填 |
| 2 | 启动数据库 | `docker compose up -d db; docker compose ps` | 容器 healthy；`001_extensions.sql` 无报错 | 待填 |
| 3 | 安装后端依赖 | `cd backend; py -3.11 -m venv .venv; .\.venv\Scripts\Activate.ps1; pip install -r requirements-dev.txt` | 无冲突；确认 PyMuPDF 能安装 | 待填 |
| 4 | 单元测试（真实依赖） | `pytest tests/unit` | 全部通过（沙箱结果为 80 通过，但用了替身模块，需在真实依赖下复验） | 待填 |
| 5 | 执行迁移 | `alembic upgrade head`（先复制 `.env.example` 为 `.env`） | 0001→0004 全部成功；`/health/db` 返回 `pgvector: true` | 待填 |
| 6 | API 测试 | `pytest tests/api` | 全部通过；若失败，区分“代码缺陷 / 测试断言依赖哈希向量表现 / 环境问题” | 待填 |
| 7 | 前端构建 | `cd frontend; npm install; npm run build` | `tsc` 与 vite 构建无错误 | 待填 |
| 8 | 手动走通主流程 | `uvicorn app.main:app --reload` + `npm run dev`；注册 → 创建知识库 → 上传 PDF/DOCX/TXT → 提问 | 能看到“成功”状态、分块与向量维度、带来源的回答 | 待填 |
| 9 | Embedding 真实接入 | `ollama pull bge-m3`，`.env` 保持默认 | 向量维度 1024 与 `EMBEDDING_DIM` 一致 | 待填 |
| 10 | 对话模型真实接入 | Ollama 本地模型和/或在线 API，在“模型设置”页测试连接并启用 | 能流式回答；切换后下一条回答显示新模型名；停止 Ollama 后提示清晰 | 待填 |
| 11 | 管理员路径 | `python -m scripts.create_admin --username admin --password ...` | “系统管理”四个标签可用，统计与实际一致 | 待填 |
| 12 | 阶段二至五验收清单 | 逐条勾选 `docs/phases/PHASE_2~5.md` 的“验收标准” | 全部勾选；未通过项记录到问题清单 | 待填 |
| 13 | 可选：重排序、维度重置 | `RERANKER=cross_encoder`；`scripts.reset_vector_dim --yes` | 在测试库验证后再用于正式库；不需要则标注“未启用” | 待填 |

## 2. 第六阶段开始前的准备工作

1. **以真实运行结果为准修复阶段二至五的缺陷**，修复在 `main` 上单独提交，标签建议 `phase5-verified`（名称待确认），再开始第六阶段。
2. 已有完整备份（见 `CURRENT_STATUS.md`）。四份交接文档是备份之后新增的，**待确认是否提交**；建议提交后重新生成一份备份并记录新的 SHA-256。
3. 建议在新分支开发：`git switch -c phase6`，不直接动 `main`。
4. 确定论文实验用的**真实语料**（文档类型、数量、中文占比）。`hash` Embedding 和测试里的样例文本不得用作论文数据。
5. 记录实验环境：CPU、内存、GPU/显存、Ollama 版本、模型名称、在线服务商与调用日期（论文 7.1、7.4 要求）。
6. 决定对话模型与 Embedding 的**最终实验配置**并固定，避免实验中途更换。

## 3. 第六阶段待办事项

依据规划文档的阶段六，以及此前拟定的实施方案。**以下均未开始，对应文件尚不存在。**

**3.1 测试**
- 补充/修正单元测试与 API 测试（以第 1 节真实运行结果为准）。
- 端到端冒烟脚本（计划名：`scripts/e2e_smoke.py`，经 HTTP 走完注册→上传→问答→越权检查）。
- 前端自动化/端到端测试（Playwright 等）：待确认是否纳入范围。

**3.2 实验（数据必须来自真实运行）**
- 检索质量脚本（计划名：`scripts/eval_retrieval.py`）：对 `vector / keyword / hybrid` 三种模式比较 Precision@K、Recall@K、MRR；标注方式建议“证据子串”，使评价不依赖切片边界。
- 对比维度候选：检索模式、`CHUNK_SIZE`/`CHUNK_OVERLAP`、`SIMILARITY_THRESHOLD`、是否重排序；问题集规模与标注规则待确认。
- 性能脚本（计划名：`scripts/benchmark.py`）：解析、分块、向量化、检索、首 token、整体耗时的均值/中位数/P95；在线与本地模型分开统计；记录样本数与环境。
- 用实验结果校准默认阈值（当前均为未校准初始值）。

**3.3 部署与文档**
- Windows 本地部署文档（从干净环境可复现）；可选 PowerShell 辅助脚本。
- 架构图、用例图、时序图（入库/问答）、E-R 图（Mermaid 源码可由现有结构直接生成，见 `PROJECT_STRUCTURE.md`）。
- 系统运行截图（必须来自真实运行）。
- 论文定稿与答辩 PPT。

**3.4 已知待收尾项**
- 评估是否实现或明确放弃：OCR、知识图谱、问题推荐、知识库共享（目前均未实现）。
- `/health/db` 出错时的 HTTP 状态码（目前保持阶段一行为）。

## 4. 论文第六章、第七章需要补充的内容

> 论文初稿第六章为“系统详细设计与实现方案”，第七章为“系统测试方案与评价”。初稿中的“计划采用/待实测”表述需要按真实结果改写。

**第六章（实现说明）：以实际代码为准改写**
- 6.1 认证：说明用 scrypt（非 bcrypt）、JWT 含 `token_version`，改密/禁用使旧令牌失效；初稿“令牌黑名单”并未采用；登录失败限流；404 防枚举。
- 6.2 知识库：补完整 CRUD 与按 owner 隔离的实现位置（`get_owned_kb`）。
- 6.3 文档处理：实际格式含 Markdown；PDF 用 PyMuPDF（回退 pypdf）；清洗规则（页眉页脚、页码、硬换行合并）；切片算法与默认参数；扫描件无 OCR 的处理方式；上传安全措施；线程池入库与失败一致性。
- 6.4 RAG：向量/关键词/混合检索与 RRF；覆盖率过滤；证据不足不调用模型；提示词要点；SSE 事件协议；引用快照。
- 6.5 模型配置：Provider 抽象、数据库配置优先于 `.env`、API Key 加密、连接测试；**初稿 4.5 提到“是否自动回退到另一提供方由用户配置”——当前未实现自动回退，需删除或标注为后续工作**。
- 6.6 管理与统计：统计项清单、延迟分位数算法、操作日志脱敏、反馈。
- 补充：关键代码片段、接口请求/响应示例、真实运行截图（均待获取）。

**第五章（数据库）需同步的差异**（虽不在要求的两章内，但与第六章实现描述直接相关）
- 新增字段：`users.is_active/token_version/last_login_at`；`documents` 的 `uploader_id/error_message/page_count/char_count/chunk_count/processed_at`；`document_chunks.char_count/search_text/search_tsv`；`messages.status/metadata`；`model_configs.temperature/max_tokens/api_key_encrypted`。
- `message_sources` 增加快照列（`document_id/rank/filename/page_number/snippet`），`chunk_id` 可为空。
- 新增表 `message_feedback`；日志表实际名为 `operation_logs`（初稿实体名 AuditLog）。
- 索引：HNSW（余弦）、GIN（`search_tsv`）、`model_configs` 部分唯一索引。

**第七章（测试与评价）**
- 7.1 测试环境：填写第 2 节记录的真实版本与硬件。
- 7.2 功能测试：TC-01~TC-10 已有对应的自动化测试用例（**已编写，尚未在真实环境运行，结果待填**）：
  TC-01/02/03 → `test_auth.py`（注册、重复注册、登录）；TC-04 → `test_documents.py::test_kb_crud_and_counts`、`test_auth.py` 隔离用例；TC-05/06 → `test_documents.py` 上传校验与解析用例；TC-07/08 → `test_chat.py`（带来源回答、证据不足）；TC-09 → `test_models.py::test_activate_switches_exclusively_and_drives_chat`（注意：用的是 fake 模型，真实 Ollama/在线切换需手动测试）；TC-10 → `test_documents.py`、`test_chat.py` 的越权用例。
- 7.3 检索效果：用真实语料和标注问题集实验，报告 Precision@K、Recall@K、MRR，并说明问题集规模、标注规则、Embedding 模型、切片参数、Top-K、阈值；三种检索模式的对比。
- 7.4 性能：按 3.2 的脚本实测并填表（均值/中位数/P95、样本数、环境）；在线与本地分开。
- 7.5 安全：把已编写的越权、令牌、上传校验、密钥不泄露、日志脱敏测试的**真实运行结果**写入；补充初稿提到但尚无自动化覆盖的项（伪造/过期 JWT 已有单元测试；超大文件与恶意文件名已有 API 测试；数据库中断与模型不可用的故障场景仅有“模型不可用”用例）。
- 7.6 结果记录表：所有“待填写”项只能用实测值替换；没有实测的保留“待实测”，不得推算。
- 统一要求：测试通过率、耗时、检索指标必须来自第 1、3.2 节的真实运行；沙箱内 80 个单元测试通过只能说明纯逻辑模块在替身环境下通过，**不能作为系统测试结论**。

## 5. 2026-12-16 进展（阶段 A 已完成）

### 第 1 节验证任务的完成情况

| # | 任务 | 状态 |
|---|---|---|
| 1 | 记录环境版本 | 已完成：Windows 11、Python 3.13.12、Node.js 22、PostgreSQL 16.16、pgvector 0.8.6 |
| 2 | 启动数据库 | 已完成：改用便携式 PostgreSQL（`_pg` + `pgdata`），非 Docker |
| 3 | 安装后端依赖 | 已完成（含 rapidocr-onnxruntime、openpyxl、python-pptx、Pillow） |
| 4 | 单元测试（真实依赖） | 已完成：85 项通过 |
| 5 | 执行迁移 | 已完成：`alembic upgrade head` 到 0005 |
| 6 | API 测试 | 已完成：64 项通过（修复前 35 项失败） |
| 7 | 前端构建 | 已完成：`npm run build` 通过 |
| 8 | 手动走通主流程 | 部分完成：已通过接口与数据库确认全流程，**浏览器端到端仍未操作** |
| 9 | Embedding 真实接入 | 已完成：在线模型 1024 维（原生 2560 维截断） |
| 10 | 对话模型真实接入 | 在线模型已完成；**Ollama 本地模型仍未验证** |
| 11 | 管理员路径 | 已完成（管理员账号口令不再写死在脚本中） |
| 12 | 阶段二至五验收清单 | 未逐条勾选，待补 |
| 13 | 可选：重排序、维度重置 | 未启用 |

### 本轮已修复

接口测试夹具与断言、上传目录测试隔离、统计时区、非法角色 422 口径、关键词检索漏召回（文件名 + 有效词元 + 迁移 0005）、`/health/system` 鉴权与限频、交付包去密钥与数据。

### 下一阶段（阶段 B）待办

1. 准备真实语料与标注问题集（不少于 50 题，覆盖单跳、多跳、无答案）；
2. 编写 `scripts/eval_retrieval.py`：三种检索模式的 P@K、R@K、MRR；
3. 编写 `scripts/benchmark.py`：解析、分块、向量化、检索、首 token、整体耗时的均值/中位数/P95，在线与本地分开；
4. 用实验结果校准 `CHUNK_SIZE`、`CHUNK_OVERLAP`、`SIMILARITY_THRESHOLD`、`KEYWORD_MIN_COVERAGE`、`RRF_K`；
5. 验证向量截断（2560 → 1024）对检索质量的影响，论文需据此如实描述；
6. 评估 OCR 在真实扫描件上的识别准确率；
7. 浏览器端到端验证与 Ollama 本地模型路径验证。

### 论文仍需同步的差异（更新）

除第 4 节原有清单外，新增：OCR 已实现（初稿仍写为后续工作）、混合检索已实现、文件格式扩展到 20 余种、
统计口径改为按 `STATS_TIMEZONE`、关键词检索纳入文件名、`/health/system` 为管理员接口、
部署方式为便携式 PostgreSQL（初稿与旧 README 写 Docker Compose）。
