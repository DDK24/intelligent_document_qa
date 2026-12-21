智能文档管理与知识问答系统 - 开发工作副本（2026-12-16）

包含：
- intelligent_document_qa/：完整项目源码及 .git 历史
- reference/：论文初稿（Markdown）、项目规划、Phase 1 ZIP

当前分支：phase5-validation
最近提交：cc99bc4 fix: make test suite pass, repair keyword retrieval, secure health endpoint
标签：phase6-a（阶段 A 完成）
数据库迁移 head：0005
验证记录：docs/VALIDATION_LOG.md

验证摘要（2026-12-16，真实环境）：单元测试 85 项、接口测试 64 项，共 149 项全部通过；
前端 npm run build 通过；迁移 0004 -> 0005 已在开发库执行；关键词检索漏召回已修复并复现验证。
未覆盖：浏览器端到端、Ollama 本地模型、OCR 准确率、并发与性能压测、向量截断影响实验。

注意：
- 本目录中的 .env、pgdata/、backup*.sql、_pw.txt 含密钥与用户数据，不要随包分发；
- 对外交付请使用重新打包的「智能文档管理与知识问答系统_源码交付包_20261216.zip」。
