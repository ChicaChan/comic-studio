# Phase 0 实际交付与验证报告

验证日期：2026-10-21。范围仅为工程骨架，未实现 26 条产品验收流程，原验收清单未改动。

## 已交付

- 根目录：MIT LICENSE、中文 README、.gitignore、全空值 .env.example、Makefile 五个目标及 Docker 构建忽略规则。
- 后端：uv 管理的 Python ≥3.12 项目与 uv.lock、唯一 /healthz 路由、环境配置、异步 SQLite、密码与 JWT 工具、九个 SQLAlchemy 2.1 声明式模型。
- 分层占位：api / engine / worker / providers 空包与四格分镜知识示例 SKILL.md。
- 迁移：异步 Alembic、初始结构迁移及不可变历史触发器。
- 前端：React 19 + TypeScript + Vite + Tailwind CSS，pages/components/lib 目录、带 baseURL 的 fetch 封装，只显示项目名与健康检查结果。
- 部署：backend/frontend/worker 三服务，后端与 worker 共用同一镜像，SQLite 和字体卷、Nginx 同源代理、Noto CJK 字体、Chromium 本体与依赖。
- 验证：12 项测试覆盖数据库真实约束、健康检查边界和安全工具；补充中文架构说明。

## 必做验证结果

| 工作目录 | 实际命令 | 结果 |
|---|---|---|
| backend | `uv sync` | 成功，Python 3.12.3；安装 53 个包，SQLAlchemy 2.1.5 |
| backend | `uv run alembic upgrade head` | 成功，迁移到 0001 |
| backend | `uv run alembic check` | 成功，没有模型与迁移结构差异 |
| frontend | `npm install` | 成功，审计无漏洞 |
| frontend | `npm run build` | 成功，TypeScript 检查与 Vite 生产构建均通过 |
| 仓库根 | `uv run --project backend ruff check backend` | All checks passed |
| 仓库根 | `make test` | 成功：Ruff 通过、pytest 12 passed、前端构建通过 |

依赖项目位于 backend，因此仓库根运行 uv 时显式使用 `--project backend`；进入 backend 后对应检查为 `uv run ruff check .`。验证过程中曾在 backend 子目录错误地重复写了 backend 相对路径，报 E902；修正路径后检查通过。

迁移文件：[0001_初始化工程骨架数据表.py](../backend/alembic/versions/0001_初始化工程骨架数据表.py)。revision 为 `0001`，没有前置迁移。在带有版本历史与非空当前指针的临时数据库上，还完成了 upgrade head → downgrade base → upgrade head。

实际依赖版本：React 19.3.1、Vite 7.3.7、Tailwind CSS 4.3.3、TypeScript 5.9.3、FastAPI 0.156.7、Alembic 1.20.0、Playwright 1.64.0。Python 3.12 环境的 SQLite 库版本为 3.45.1。

## 实际数据库结构

以下内容直接读取迁移后的 `data/comic-studio.db` 的 PRAGMA；容器内数据库另行检查，表、主外键、唯一索引、队列索引和保护触发器均一致。

实际表清单：`alembic_version`、`asset`、`character`、`generation_job`、`page`、`page_render`、`panel`、`panel_version`、`project`、`user`。

| 表 | 主键 | 外键 | 实际唯一索引 |
|---|---|---|---|
| `alembic_version` | `(version_num)` | 无 | `sqlite_autoindex_alembic_version_1(version_num)` |
| `asset` | `(id)` | `(owner_id) → user(id)` | 无独立唯一索引 |
| `character` | `(id)` | `(reference_asset_id) → asset(id)`<br>`(project_id) → project(id)` | 无独立唯一索引 |
| `generation_job` | `(id)` | `(reference_asset_id) → asset(id)`<br>`(project_id) → project(id)`<br>`(panel_id, project_id) → panel(id, project_id)` | `ix_generation_job_idempotency_key(idempotency_key)` |
| `page` | `(id)` | `(project_id) → project(id)` | `sqlite_autoindex_page_2(project_id, index)`<br>`sqlite_autoindex_page_1(id, project_id)` |
| `page_render` | `(id)` | `(project_id) → project(id)`<br>`(page_id, project_id) → page(id, project_id)`<br>`(asset_id) → asset(id)` | 无独立唯一索引 |
| `panel` | `(id)` | `(project_id) → project(id)`<br>`(page_id, project_id) → page(id, project_id)`<br>`(current_version_id, id) → panel_version(id, panel_id)` | `sqlite_autoindex_panel_2(page_id, index)`<br>`sqlite_autoindex_panel_1(id, project_id)` |
| `panel_version` | `(id)` | `(reference_asset_id) → asset(id)`<br>`(project_id) → project(id)`<br>`(panel_id, project_id) → panel(id, project_id)`<br>`(asset_id) → asset(id)` | `sqlite_autoindex_panel_version_1(id, panel_id)` |
| `project` | `(id)` | `(owner_id) → user(id)` | 无独立唯一索引 |
| `user` | `(id)` | 无 | `sqlite_autoindex_user_1(email)` |

业务表的 INTEGER 主键由 SQLite rowid 保证唯一，没有额外的主键索引文件。`sqlite_autoindex_*` 是 SQLite 为 UNIQUE 或非整数主键实际建立的索引，不是额外手写索引。

模型中的命名唯一约束与实际索引对应关系：

| 命名约束 | 实际内容 | SQLite 索引 |
|---|---|---|
| uq_user_email | user(email) | sqlite_autoindex_user_1 |
| uq_page_id_project | page(id, project_id) | sqlite_autoindex_page_1 |
| uq_page_project_index | page(project_id, index) | sqlite_autoindex_page_2 |
| uq_panel_id_project | panel(id, project_id) | sqlite_autoindex_panel_1 |
| uq_panel_page_index | panel(page_id, index) | sqlite_autoindex_panel_2 |
| uq_panel_version_id_panel | panel_version(id, panel_id) | sqlite_autoindex_panel_version_1 |

所有外键更新、删除动作均为 NO ACTION，避免删除父对象时悄悄级联销毁历史。资产外键只保证资产存在，未来服务层仍须验证资产 owner_id 与项目所有者一致；本阶段未实现鉴权或业务查询。

## 实际普通索引

| 表 | 索引及列序 |
|---|---|
| `asset` | `ix_asset_owner_id(owner_id)` |
| `character` | `ix_character_reference_asset_id(reference_asset_id)` |
| `character` | `ix_character_project_id(project_id)` |
| `generation_job` | `ix_generation_job_status_created_at(status, created_at)` |
| `generation_job` | `ix_generation_job_reference_asset_id(reference_asset_id)` |
| `generation_job` | `ix_generation_job_project_id(project_id)` |
| `generation_job` | `ix_generation_job_panel_id(panel_id)` |
| `page` | `ix_page_project_id(project_id)` |
| `page_render` | `ix_page_render_project_id(project_id)` |
| `page_render` | `ix_page_render_page_id(page_id)` |
| `page_render` | `ix_page_render_asset_id(asset_id)` |
| `panel` | `ix_panel_project_id(project_id)` |
| `panel` | `ix_panel_page_id(page_id)` |
| `panel` | `ix_panel_current_version_id(current_version_id)` |
| `panel_version` | `ix_panel_version_reference_asset_id(reference_asset_id)` |
| `panel_version` | `ix_panel_version_project_id(project_id)` |
| `panel_version` | `ix_panel_version_panel_id(panel_id)` |
| `panel_version` | `ix_panel_version_asset_id(asset_id)` |
| `project` | `ix_project_owner_id(owner_id)` |

`generation_job` 的幂等索引是 `ix_generation_job_idempotency_key(idempotency_key)`，unique=1；排队索引是 `ix_generation_job_status_created_at(status, created_at)`，列序已实际核对。

## 约束与容器验证

- 所有业务表包含主键与 created_at；除身份根 user 外，全部包含 owner_id 或 project_id，并为隔离列建立索引。
- panel、panel_version、page_render 额外增加 project_id；父子复合外键拒绝跨项目关联，当前指针复合外键拒绝引用别格版本。
- `panel_version_no_update`、`panel_version_no_delete`、`panel_version_no_replace` 三个实际触发器保护历史。原始 SQL 的 UPDATE、DELETE、INSERT OR REPLACE 均在测试中失败，同格指针切换及回滚成功。
- 任务状态、非负尝试次数、固定 2x2、0–3 格序、页序/格序唯一等约束均已建立；任务幂等键重复插入被数据库拒绝。
- 真实异步连接：journal_mode=wal、foreign_keys=1、busy_timeout=5000；PRAGMA foreign_key_check 返回空列表。
- Docker Compose 配置校验、三服务 build、up --wait 均成功。backend 与 worker 的实际镜像 ID 相同。
- 直连 `http://localhost:8000/healthz` 和前端代理 `http://localhost:5173/api/healthz` 均返回 `{"status":"ok"}`。
- 容器内 Chromium 实际访问前端，HTTP 200、标题 comic-studio、正文只显示项目名和 `/healthz：正常`。
- 容器内 `fc-match 'Noto Sans CJK SC'` 返回 Noto Sans CJK SC，Chromium 可成功启动；容器 SQLite 为 WAL，迁移版本 0001。
- 验证后已执行 compose down，未删除数据卷，镜像与依赖保留。本地由空模板生成的 .env 亦保留，并被 .gitignore 排除；没有配置模型密钥。

## 与预期不同及尚存边界

1. 给定计划书没有“Codex 评审第 5 条”的原文，按本次明确提供的字段与约束实现。SQLite 不支持计划书提到的 SKIP LOCKED，后续 worker 需使用 SQLite 可行的原子事务；本阶段 worker 仅等待信号。
2. 为直接支持按项目过滤与复合外键，增加三个 project_id 字段及其父表唯一键；这超出最初字段枚举，但没有新增业务行为。
3. 为兼容 passlib[bcrypt]，额外固定 bcrypt 4.0.1。测试存在一条 Passlib 导入 Python crypt 模块的弃用警告，12 项测试均通过；未屏蔽该警告。
4. npm 12 首次安装提示阻止 esbuild postinstall，但本机与容器生产构建均成功。Playwright 的 FFmpeg 首个下载源出现 DNS 失败，工具自动改用备用源并完成安装，未修改为不可信下载源。
5. 首次 Docker 构建需下载 Chromium 和系统依赖，耗时数分钟；README 的“60 秒”指启动操作步骤，不承诺冷构建时长。此环境的普通用户无 Docker socket 权限，实测 Docker 命令用 sudo -n 完成，未修改系统权限。
6. SQLite 不持久化 SQLAlchemy 字段/表注释，中文说明保留在模型、迁移与文档。schema 约束不等于完整用户鉴权，26 条产品验收状态维持未完成。

没有添加除 /healthz 外的 API 路由，没有实现生成、确定性引擎、任务执行或业务页面，没有调用图像/文本服务，没有引入被禁止的框架或数据库，也没有 git commit、git push 或创建远程仓库。
