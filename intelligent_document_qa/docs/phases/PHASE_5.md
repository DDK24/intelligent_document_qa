# 阶段五：高级检索、管理后台、统计与反馈

## 目标
混合检索（向量 + 关键词）与可选重排序；管理后台与统计；操作日志；问答反馈；检索质量可对比（实验脚本在阶段六）。OCR / 知识图谱**未实现**（P2 可选项，已在文档中标注）。

## 新增/修改文件
- 检索：`ai/tokenize.py`、`ai/fusion.py`、`ai/rerank.py`、`services/retrieval.py`（重写，接口向后兼容，新增 `mode`）
- 数据：`models/knowledge.py`（+`search_text`、生成列 `search_tsv`、GIN 索引）、`models/chat.py`（+`MessageFeedback`）、迁移 `0004`（含对已有分块的回填）
- 统计与管理：`services/stats.py`、`api/stats.py`（`/api/stats/me`、`/api/admin/{stats,logs,system}`）、`api/chat.py`（反馈、`mode` 参数）
- 脚本：`scripts/reset_vector_dim.py`
- 前端：`pages/AdminPage.tsx`（统计/用户/日志/系统）、仪表盘真实数据、问答页反馈按钮与检索方式选择
- 测试：`tests/unit/test_tokenize_fusion.py`、`tests/api/test_hybrid.py`、`tests/api/test_stats_admin.py`

## 关键设计
- **中文关键词检索不依赖 PostgreSQL 中文分词**：应用侧把中文切成字二元组、英文/数字按词，再编码成纯 ASCII（中文词元→`x`+码点十六进制）存入 `search_text`，由数据库生成 `tsvector`（`simple` 配置）并建 GIN 索引。这样与数据库区域设置无关，且查询串只含字母数字，不存在 tsquery 注入。代价：没有真正的词级分词与 BM25，只是二元组 + `ts_rank_cd`。
- **噪声过滤**：关键词命中必须覆盖至少 `KEYWORD_MIN_COVERAGE`（默认 30%）的查询词元，避免问句里的“什么”“怎么”撞上无关片段；单个汉字不作为词元。
- **RRF 融合**（k=60）：只用名次，不要求向量相似度与全文分数可比。混合模式下，向量路先按 `SIMILARITY_THRESHOLD` 过滤，关键词路保留精确词命中，所以“错误码 ERR-40417”这类编号/专有名词即使向量相似度低也能找到。
- **重排序**：`RERANKER=cross_encoder` 时对候选池重排，默认关闭；依赖 sentence-transformers，本阶段未实测。
- **统计**：全部由数据库聚合；无数据时成功率、延迟显示 `—`/null 而不是 0 或 100%。延迟用 `percentile_cont` 计算中位数与 P95，样本来自每条回答记录的耗时。
- **反馈**：每人每条回答一条评价，可修改；只能评价自己会话中的 AI 回答。
- 管理员面板可禁用/启用用户、设置角色、重置密码（均使旧令牌失效），不能操作自己。

## 运行
```powershell
cd backend; alembic upgrade head      # 0004 会回填已有分块的关键词列
uvicorn app.main:app --reload
# 用管理员登录 → 左侧出现“系统管理”
```

## 测试
```powershell
pytest tests/unit
pytest tests/api/test_hybrid.py tests/api/test_stats_admin.py
```

## 验收标准
- [ ] 问答页可切换“混合/向量/关键词”，搜索“错误码 ERR-xxxx”这类精确编号，混合/关键词模式能命中
- [ ] 管理员能看到用户数、文档数、解析成功率、近 7 天问答、延迟分位数，且与实际操作一致
- [ ] 操作日志能按类型/失败过滤，且不含密码与完整 API Key
- [ ] 回答下方 👍/👎 可提交并可修改
- [ ] 普通用户访问任何 `/api/admin/*` 为 403

## 风险
- 二元组关键词检索在大语料下精度有限；真实的混合检索收益需要阶段六实验量化。
- 向量检索带过滤条件时 HNSW 可能返回少于 top_k 条（小规模数据库会走顺序扫描，不受影响）。
- `reranker`、`scripts.reset_vector_dim` 未在沙箱实测，使用前请先在测试库验证。
