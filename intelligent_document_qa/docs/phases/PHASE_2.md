# 阶段二：用户系统与数据库

## 目标
SQLAlchemy 模型 + Alembic 迁移；注册/登录/JWT；密码哈希；角色与资源级权限隔离；前端登录/注册/退出。

## 阶段一遗留问题（本阶段已修复）
| 问题 | 影响 | 处理 |
|---|---|---|
| `database/init/001_extensions.sql` 末尾是字面量 `\n`（反斜杠+n） | psql 会把它当成非法元命令；首次初始化数据库可能失败 | 改为真实换行；迁移 0001 也会幂等执行 `CREATE EXTENSION IF NOT EXISTS vector` 兜底 |
| `.env`、`UPLOAD_DIR` 依赖启动目录 | 在项目根目录与 backend 目录启动结果不同，上传目录可能落到 `backend/storage` | 统一按项目根目录解析 |
| CORS 来源写死 | 换端口/域名需改代码 | 改为 `CORS_ORIGINS` 配置 |
| `/health/db` 不检查 pgvector | 阶段一验收项“pgvector 已启用”无法由接口确认 | 新增 `pgvector` 字段（原有字段不变，向后兼容） |

## 改动文件
见 `git diff phase1..phase2 --stat`。核心：
- `backend/app/core/config.py`（扩展）、`db.py`（增加 Base/get_db）
- `backend/app/core/security.py`：scrypt 密码哈希 + JWT
- `backend/app/core/ratelimit.py`：登录失败限流
- `backend/app/models/{user,knowledge,system}.py`：users / knowledge_bases / operation_logs
- `backend/alembic/**`：迁移 0001
- `backend/app/api/{deps,auth,admin,knowledge_bases}.py`
- `backend/app/services/audit.py`：审计日志（自动脱敏）
- `backend/scripts/create_admin.py`
- `backend/tests/**`
- `frontend/src/{api,auth,hooks,pages}/**`、`App.tsx`

## 关键设计
- **密码哈希**：标准库 `hashlib.scrypt`（N=2^14, r=8, p=1，16 字节随机盐），不用 passlib/bcrypt，避免两者的版本冲突。
- **JWT**：HS256，含 `sub`、`exp`、`tv`（token_version）。修改密码、管理员禁用/重置密码会递增 `token_version`，旧令牌立即失效。角色与启用状态每次请求从数据库读取，不信任令牌里的声明。
- **资源隔离**：`get_owned_kb()` 对“不存在”和“不属于你”都返回 404；管理员同样不能读取他人私有知识库内容。
- **防枚举/暴力破解**：用户不存在时也执行一次哈希校验；同一（用户名+IP）连续失败 5 次锁定 300 秒（进程内存实现，仅适合单机）。
- 本阶段仅提供知识库的创建/列表/详情，作为资源隔离的载体；完整 CRUD 在阶段三。

## 运行
```powershell
docker compose up -d db
cd backend; .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload
# 另一个终端
cd frontend; npm install; npm run dev
```

## 测试
```powershell
cd backend
pip install -r requirements-dev.txt
pytest                      # 全部
pytest tests/unit           # 不需要数据库
```
- `tests/unit/test_security.py`：哈希、JWT（过期/篡改/alg=none/缺 sub）、限流。
- `tests/api/test_auth.py`：注册/登录/邮箱登录/冲突/校验/限流/改密使旧令牌失效/禁用用户/管理员权限/审计日志不含密码/用户隔离。
- `tests/api/test_migrations.py`：迁移可执行，表齐全，pgvector 已启用，模型与迁移在表/列层面一致。

## 验收标准
- [ ] `alembic upgrade head` 成功，`/health/db` 返回 `pgvector: true`
- [ ] 可注册、登录，`/docs` 中 Authorize 可用
- [ ] 无 Token 访问 `/api/auth/me`、`/api/knowledge-bases` 返回 401
- [ ] 用户 B 访问用户 A 的知识库 id 返回 404，列表看不到
- [ ] 普通用户访问 `/api/admin/users` 返回 403
- [ ] 前端可注册、登录、退出；刷新页面保持登录

## 风险
- 登录限流在内存中，多进程部署时各进程独立计数。
- JWT 存放在 localStorage，存在 XSS 窃取风险；本系统不渲染不可信 HTML，答辩演示可接受，生产建议改 HttpOnly Cookie。
