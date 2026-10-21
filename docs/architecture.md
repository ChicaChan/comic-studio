# Phase 0 架构与数据约束

产品范围来自 `/home/ubuntu/comic-agent-plan.md` 与仓库内 [26 条验收清单](P0-acceptance.md)。本阶段只建立运行、数据和迁移边界，不实现产品验收流程。所提供的计划书没有“Codex 评审第 5 条”的原文；模型按本次任务中明确列出的九张表和约束落地。

## 四层边界

Web（React 19 / Vite / Tailwind）→ API（FastAPI / Pydantic）→ 确定性引擎（校验、排版、导出）→ 独立 worker 与图像/文本薄适配器。引擎不访问网络，模型适配器不持有产品状态，任务真源始终在数据库。

当前 Web 只显示项目名与 `/healthz` 探活结果；API 只有 `/healthz`，不启用 OpenAPI 或文档路由。`engine/`、`providers/`、`api/`、`worker/` 保持空包。Compose 的 worker 使用同一后端镜像等待系统信号，不领取、执行或恢复任务。

SQLite 通过 `sqlite+aiosqlite` 异步驱动访问。每个连接设置 `journal_mode=WAL`、`foreign_keys=ON`、`busy_timeout=5000`。不引入 PostgreSQL、Redis 或 Celery。SQLite 不支持 `SELECT FOR UPDATE SKIP LOCKED`，计划书中的这段队列 SQL 不能直接用于 SQLite；后续执行器需要实现 SQLite 可用的原子领取事务，本阶段不实现领取逻辑。

## 数据与隔离

九张业务表为 `user`、`project`、`asset`、`character`、`page`、`panel`、`panel_version`、`generation_job`、`page_render`；另有 Alembic 管理的 `alembic_version` 表。模型与迁移中的中文表注释、字段注释解释其用途。SQLite 本身不保存 SQLAlchemy 的数据库注释，这些说明保存在代码和迁移文件里。

- `user.id` 是身份根；`project.owner_id`、`asset.owner_id` 外键指向用户并建索引。
- `character`、`page` 和 `generation_job` 按 `project_id` 查询；为避免单格、版本与成图按裸 ID 查询，额外给 `panel`、`panel_version`、`page_render` 添加有索引的 `project_id`。
- 页面到单格、单格到版本/任务、页面到成图使用包含 `project_id` 的复合外键，防止把子记录挂到另一个项目的父记录。
- 复合外键需要父表的唯一键，故增加 `page(id, project_id)`、`panel(id, project_id)` 与 `panel_version(id, panel_id)` 唯一约束。
- `page(project_id, index)`、`panel(page_id, index)` 唯一；页序从 0 开始，格序限制为 0–3，布局用 CHECK 固定为 `2x2`。这些约束保证最多四格；必须恰好四格的分镜校验留到后续引擎实现。
- `generation_job.idempotency_key` 具有显式唯一索引；另有 `(status, created_at)` 索引供后续取任务使用。状态限定为 `queued/running/succeeded/failed`。

未来服务层必须先以 `project.owner_id = 当前用户` 校验项目，再携带 `project_id` 查询子资源；资产必须携带 `owner_id` 查询，并在绑定任何资产外键前确认与项目所有者一致。外键完整性不是用户鉴权，也不会自动过滤 SQL；本阶段没有业务查询或路由，尚未实现完整验收项 A4。`user.daily_quota` 初值为 0，具体额度分配、每日统计与并发限制留到后续阶段。

## 不可变历史与循环外键

`panel_version` 保存模型、实际提示词、参考图和结果快照，只允许 INSERT。迁移创建三个 SQLite 触发器，拒绝 UPDATE、DELETE 和用 `INSERT OR REPLACE` 覆盖已有 ID。生成中的状态变化应放在 `generation_job`；版本在未来执行完成后一次性追加。

`panel(current_version_id, id)` 复合外键指向 `panel_version(id, panel_id)`，所以当前指针只能指向本格版本。初建单格时指针为空，追加版本后才切换；回滚只修改指针。`use_alter=True` 解决 SQLAlchemy 的循环依赖排序，SQLite 建表 SQL 仍内联该外键。回退初始迁移会销毁表与历史，不是用户可用的版本回滚操作。

## 配置与部署

后端读取仓库根 `.env`，进程环境变量优先，空值使用默认值；密钥使用 `SecretStr` 且不写入数据表。未设置至少 32 字节的 `SECRET_KEY` 时 JWT 工具拒绝签发与解析，健康检查不要求密钥。Passlib 固定搭配 bcrypt 4.0.1，以兼容其密码处理接口；超过 bcrypt 72 字节上限时明确拒绝，避免静默截断。

前端默认以 `/api` 为 baseURL，经 Vite 或 Nginx 代理到后端，避免放宽 CORS。唯一公开构建变量 `VITE_API_BASE_URL` 可覆盖 baseURL；Compose 通过构建参数传入，修改后需重建前端，任何 API key 都不得进入 `VITE_` 变量。

Compose 只有 backend、frontend、worker 三个服务。后端启动命令先执行迁移，再启动 Uvicorn；其他服务等待探活通过。SQLite 与预留素材目录位于 `sqlite-data` 卷；`noto-fonts` 卷首次从已安装 `fonts-noto-cjk` 的后端镜像复制字体，然后只读挂载给后端与 worker。后端镜像执行 `playwright install --with-deps chromium`，本阶段不进行页面合成。
