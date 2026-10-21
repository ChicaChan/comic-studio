# Phase 1 实际交付与验证报告

验证日期：2026-10-21。唯一实施规格为 `/tmp/phase1-spec.md`，已完整阅读后实施。范围为后端鉴权、项目、角色参考图、文本 provider、灵感、分镜及 Skill 注入。

## 实现结果

- 注册使用 bcrypt，密码至少 8 位，沿用现有工具的 72 个 UTF-8 字节上限，邮箱规范化后唯一，冲突返回 409。登录返回 JWT、bearer 类型和有效秒数；缺失、无效、过期、未知用户、停用账号的 token 返回 401。
- 所有项目接口均依赖当前用户；项目及其子资源统一经过 `id + owner_id` 归属查询，跨用户访问返回相同的 404，不调用文本 provider。角色还按 `character_id + project_id` 查询，阻止同一用户跨项目访问其他角色。
- 项目 CRUD 包含标题、题材、画风、语言；创建项目、默认 page 和四个空 panel 在同一事务提交。默认页 index=0、layout=2x2，格序为 0–3。删除依次清理本阶段角色、单格和页面，资产记录独立保留。
- 参考图仅接受真实 PNG/JPEG，校验声明媒体类型与实际格式一致；损坏、伪造内容返回 415。逐块计数，上限 10MB（10485760 字节），超限 413 并明确说明限制。以 UUID 重命名落盘后，通过 Pillow 读取宽高并计算 sha256、bytes，保存 reference 资产和角色引用。失败会清理落盘文件，替换失败保留原资产引用。
- `TEXT_PROVIDER` 默认为 mock，兼容适配器通过 httpx 请求 `/chat/completions`，优先 JSON response_format；仅在服务明确拒绝 JSON 格式参数时回退到提示约束及 JSON 提取，不对鉴权、限流或普通服务异常盲目回退。
- 灵感响应为 `{"candidates": [...]}`，严格要求三个候选，每个四条非空 beats；应用接口直接接收一个候选，将标题、画风和四条 scene 一次提交。
- 分镜生成严格要求四格，每格五个非空字符串，dialogue 最多 60 字；错误返回 502 和「模型返回结构不合法」及校验原因摘要。先完整校验再修改 ORM 对象，四格在一次事务提交，不补空、不返回部分结果。读取分镜为 `{"panels": [...]}`，包含格序和 ID；初建项目的空格按规格可读取，生成输入与结果仍独立严格校验。
- Skill 文件实际提供起承转合、景别选择、可绘制动作、可见表情、短台词及反转规则；loader 将完整正文注入灵感、分镜 system prompt，`GET /api/skills` 返回名称、描述和正文以供审阅。

## 最终实际检查

| 工作目录 | 命令 | 结果 |
|---|---|---|
| backend | `TEXT_PROVIDER=mock UV_OFFLINE=1 uv run pytest -q` | **90 passed, 1 warning in 53.53s** |
| 仓库根目录 | `UV_OFFLINE=1 uv run --project backend ruff check backend` | **All checks passed!** |
| backend | 在新建临时 SQLite 数据库执行 `alembic upgrade head` 后 `alembic check`，由离线 uv 启动 | **No new upgrade operations detected.** |

90 项包含 Phase 0 的 12 项、Phase 1 接口测试 68 项、文本 provider 测试 10 项。警告为现有 Passlib 引入 Python `crypt` 模块的 DeprecationWarning，未屏蔽。

所有 API 测试通过 ASGITransport 在进程内执行，文本结果来自 FakeTextProvider。兼容适配器测试仅使用 httpx MockTransport。全测试集的自动夹具阻断真实 HTTP 传输、DNS、socket connect/connect_ex；最终执行还设置 UV_OFFLINE=1，未进行外部网络调用。SQLite 从真实 Alembic 迁移产物逐测试备份，图片目录使用临时目录，不污染默认数据库。

## 越权矩阵的实际独立断言

下列每一行都是独立的参数化测试案例，用户 B 访问用户 A 的资源，分别断言状态码 404、相同的「项目不存在」响应、panel 全持久字段未改动、provider 未被调用。

| 操作 | 路径 | 状态码 |
|---|---|---|
| 读取项目 | `GET /api/projects/{pid}` | 404 |
| 修改项目 | `PATCH /api/projects/{pid}` | 404 |
| 删除项目 | `DELETE /api/projects/{pid}` | 404 |
| 创建角色 | `POST /api/projects/{pid}/characters` | 404 |
| 上传参考图 | `POST /api/projects/{pid}/characters/{cid}/reference` | 404 |
| 生成灵感 | `POST /api/projects/{pid}/inspiration` | 404 |
| 生成分镜 | `POST /api/projects/{pid}/storyboard` | 404 |
| 读取角色列表 | `GET /api/projects/{pid}/characters` | 404 |
| 修改角色 | `PATCH /api/projects/{pid}/characters/{cid}` | 404 |
| 删除角色 | `DELETE /api/projects/{pid}/characters/{cid}` | 404 |
| 应用灵感 | `POST /api/projects/{pid}/inspiration/apply` | 404 |
| 读取分镜 | `GET /api/projects/{pid}/storyboard` | 404 |

另有所有 14 个项目相关路由缺失 token 时分别返回 401、项目列表仅返回自己的项目、同一用户跨项目修改/删除/上传角色也返回 404 的覆盖。

## 坏结果和文件边界证据

- 灵感缺字段、仅两个候选、三条/五条 beats、空白标题、非字符串、额外字段均返回 502，数据库 panel 完全未改动。
- 分镜三格/五格、缺字段、空白表情、61 字台词、非字符串、额外字段均返回 502；分别对初始空格和已有有效分镜验证，前面的合法格也不得被部分写入。快照读取新数据库会话中的 panel 全部持久字段，包含 ID 和创建时间。
- 60 字台词接受，61 字拒绝。
- PNG、JPEG 正常上传的哈希、尺寸、字节数、文件内容和角色引用均核验；文件名使用 UUID，客户端路径和原名不参与服务端文件路径。
- 恰好 10MB 的有效图片文件接受，11MB 返回 413 且错误明确写出 10MB；文本、伪造 PNG、媒体类型不匹配、损坏文件返回 415；失败无文件或资产残留，原参考图替换失败时引用保持不变。
- 兼容 provider 的 JSON 模式、明确不支持参数时的回退、JSON 提取、普通 HTTP 错误不回退、坏 JSON 和非对象响应均由 MockTransport 检查。

## 新增文件（13 个）

- `backend/app/api/auth.py`
- `backend/app/api/characters.py`
- `backend/app/api/creative.py`
- `backend/app/api/dependencies.py`
- `backend/app/api/projects.py`
- `backend/app/api/schemas.py`
- `backend/app/providers/base.py`
- `backend/app/providers/fake.py`
- `backend/app/providers/openai_compat.py`
- `backend/app/skills/loader.py`
- `backend/tests/test_phase1_api.py`
- `backend/tests/test_text_provider.py`
- `docs/Phase-1-report.md`

## 修改文件（9 个）

- `.env.example`：补充文本 provider 和参考图目录配置说明，值继续留空。
- `backend/app/core/config.py`：新增 mock/openai_compat 配置和受控资产目录。
- `backend/app/core/security.py`：更新模块说明，密码和 JWT 算法沿用原实现。
- `backend/app/main.py`：挂载本阶段路由，保留存活探针，接口文档继续关闭。
- `backend/app/models/panel.py`：为循环外键中的主键显式设置 `autoincrement="ignore_fk"`，修复 ORM 创建默认四格时无法识别 SQLite 自增的问题；无表结构变更。
- `backend/app/providers/__init__.py`：实现 provider 配置选择依赖。
- `backend/app/skills/comic-panel-grammar/SKILL.md`：扩充实际分镜知识。
- `backend/tests/conftest.py`：强制 mock 默认值并阻断外部网络。
- `backend/tests/test_health.py`：删除 Phase 0「只有存活探针路由」的过时断言，保留健康响应和关闭文档的检查。

## 妥协与边界

没有为通过测试放宽 Pydantic、伪造测试结果、跳过/标记 xfail 测试或降低 bcrypt 代价。对旧健康检查断言的修改源于 Phase 1 必须新增路由；`Panel.id` 的调整是实际 ORM 自增缺陷修复，临时迁移数据库验证及 Alembic check 均通过，不改变外键和历史保护约束。

注册密码沿用 Phase 0 的 bcrypt 72 字节上限，超限明确返回 422，避免静默截断。10MB 明确采用 10×1024×1024 字节，并在错误中给出精确值。

首轮检查曾暴露 ORM 自增问题和少量长行错误；修复后完成上述最终全量检查。真实外部文本服务未联调，兼容行为仅由 mock 验证，符合本次禁网要求。

未修改生图、worker、排版合成或前端；未引入依赖框架；未执行 git commit 或 push。当前目录不含 Git 仓库元数据，文件清单依据本次实际编辑记录整理。
