# 验证记录（VALIDATION_LOG）

> 记录日期：2026-12-08。验证对象：`phase5-validation` 工作副本。所有验证均在独立解压目录执行，原始备份 ZIP 未修改。

## 本轮环境

| 项目 | 实际值 |
|---|---|
| Python | 3.13.5（不是项目建议的 3.11/3.12） |
| Node.js | v22.16.0 |
| npm | 10.9.2 |
| Docker | 未安装/命令不可用 |
| PostgreSQL 客户端 | `psql` 不可用 |
| Python `psycopg` | 未安装 |
| Python `pgvector` | 未安装 |

## 本轮执行结果

| 检查 | 命令/方式 | 结果 | 说明 |
|---|---|---|---|
| Python 语法编译 | `python -m compileall -q app scripts tests` | 通过 | 不代表运行时集成通过 |
| 单元测试 | `python -m unittest discover -s tests/unit -t . -v` | 80/80 通过 | 使用当前环境已安装依赖；Python 版本为 3.13.5 |
| 单元测试（pytest） | `python -m pytest tests/unit -q` | 80/80 通过 | 0.84 秒 |
| 前端依赖安装 | `npm install --no-audit --no-fund` | 未完成 | 执行超时；未生成 `node_modules` 或 `package-lock.json` |
| Docker / PostgreSQL | `docker --version`、`psql --version` | 不可执行 | 当前环境无 Docker 和 psql，未尝试迁移 |
| Alembic 链条静态检查 | 检查 `0001`–`0004` revision/down_revision | 通过 | 静态确认 0001→0002→0003→0004 连续；不等同于数据库执行成功 |

## 当前结论

1. 后端纯逻辑单元测试在当前 Python 3.13.5 环境中通过。
2. 项目建议的 Python 3.11/3.12 环境尚未实测。
3. Alembic 迁移尚未在 PostgreSQL/pgvector 上执行。
4. 61 个 API 测试尚未执行。
5. 前端尚未安装依赖，`npm run build` 尚未执行；本轮安装超时不能判定为前端代码构建失败。
6. 真实 Ollama/OpenAI-compatible 模型调用、浏览器 SSE 和真实文件端到端流程仍未验证。

## 2026-12-16 真实环境复测与修复

> 验证对象：`phase5-validation` 工作副本（已提交 `167f522`，本轮修复在其上继续）。
> 环境：Windows 11、Python 3.13.12、Node.js 22、PostgreSQL 16.16 + pgvector 0.8.6（便携式部署，非 Docker）。
> 数据库、Embedding、对话模型、OCR、LibreOffice 均在运行中。

### 本轮发现的问题

| 问题 | 现象 | 处理 |
|---|---|---|
| 接口测试从未真正跑通 | 61 个用例 35 个失败；根因是测试夹具使用 2 字符用户名，而注册规则要求 3–32 位 | 夹具统一补齐为合法用户名；`register()` 保持不变（它要验证非法用户名被拒绝） |
| 失败用例互相干扰 | 断言「上传目录为空」的用例被前序用例留下的文件误报 | 新增每个用例清空上传目录的夹具 |
| 非法角色返回 400 而非 422 | 自保护分支先于角色校验触发 | `UserPatch.role` 改为 `Literal`，参数校验阶段即返回 422 |
| 统计跨日错位 | 近 7 天按 UTC 归并，当天数据落到前一天 | 改为由数据库按 `STATS_TIMEZONE`（默认 Asia/Shanghai）换算 |
| 关键词检索漏召回 | 「织语和专利有什么区别」返回 0 条；文件名不参与检索，覆盖率被跨词二元组稀释 | 文件名写入检索文本（迁移 0005 回填）；覆盖率只统计有效词元 |
| 健康检查未鉴权 | `/health/system` 匿名可访问，暴露版本与模型名，刷新会触发真实计费调用 | 改为仅管理员可访问，强制刷新按用户限频（3 次/分钟） |

### 本轮执行结果

| 检查 | 命令 | 结果 |
|---|---|---|
| 单元测试 | `pytest tests/unit -q` | 80 → 85 通过（新增有效词元、文件名覆盖率用例） |
| 接口测试 | `pytest tests/api -q` | 61 → 64 通过（新增文件名召回、无关查询、健康检查鉴权与限频用例） |
| 全部测试 | `pytest tests/unit tests/api -q` | **149 通过，0 失败**（约 115 秒） |
| 数据库迁移 | `alembic upgrade head` | 0004 → 0005 成功，开发库已回填文件名检索文本 |
| 检索修复验证 | 只读脚本调用 `keyword_search` | 同一查询由 0 条变为 20 条，命中文件含《专利.txt》 |
| 前端构建 | `npm run build` | 通过（tsc -b 与 vite build 均无错误） |

### 仍未覆盖

- 未在浏览器中实际操作界面，端到端流程仅通过接口与数据库状态间接确认；
- Ollama 本地模型路径未验证（当前生效的是在线模型）；
- 向量截断（2560 → 1024）对检索质量的影响未做实验；
- OCR 识别准确率未评估（目前只有 1 份扫描件的成功记录）；
- 未做并发与性能压测。

## 2026-12-16 接口规范化与配置集中化（第二轮）

| 项 | 改动 | 验证 |
|---|---|---|
| `GET /health/system` | 改为只读：不触发远程探测，命中缓存或提示「尚未检测」 | `test_health_get_does_not_probe_remote_services` |
| `POST /health/system/refresh` | 强制重新探测（管理员 + 每用户 3 次/分钟） | `test_system_health_refresh_is_rate_limited`、`test_refresh_result_is_served_by_get` |
| `GET /health/db` | 数据库不可用时返回 503（此前为 200 + error 体） | `test_health_db_returns_503_when_database_unavailable` |
| 端口配置 | 新增 `DB_PORT` / `BACKEND_PORT` / `FRONTEND_PORT`，`start.ps1` 与 `frontend/vite.config.ts` 都从 `.env` 读取 | 配置解析实测 `port=5173`、`proxy=http://127.0.0.1:8000` |

本轮测试：单元 85 + 接口 68 = **153 项通过**（新增 `tests/api/test_health.py` 6 项）；`npm run build` 通过。

## 下一步

按 `NEXT_TASKS.md` 进入阶段 B：准备真实语料与标注问题集，编写检索评估与性能脚本，用实验数据校准默认参数；
随后补齐论文所需的图表与章节。不得将本记录中的测试结果扩大解释为完整系统验收通过。
