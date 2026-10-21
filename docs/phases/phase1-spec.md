# Phase 1：鉴权 + 项目/角色 + 灵感 + 分镜

Phase 0 骨架已完成并通过验证（12 项测试、ruff、alembic check 全绿）。本阶段按 `docs/P0-acceptance.md` 推进。

只做本文列出的范围，**不要碰生图、不要碰 worker、不要碰排版合成**。

## 1. 鉴权（验收 A3、A4）

- `POST /api/auth/register`：email + password（至少 8 位），密码 bcrypt 哈希，邮箱唯一冲突返回 409
- `POST /api/auth/login`：返回 JWT（access_token + token_type + expires_in）
- `GET /api/auth/me`：需要 token，返回当前用户
- 依赖注入 `get_current_user`；未带 token 或 token 无效统一返回 401
- **所有项目相关接口必须挂这个依赖**

## 2. 项目 CRUD（验收 B1、A4）

- `POST /api/projects`、`GET /api/projects`（只返回自己的）、`GET /api/projects/{id}`、`PATCH /api/projects/{id}`、`DELETE /api/projects/{id}`
- **隔断策略：访问别人的项目一律返回 404（不是 403）**，避免通过状态码探测项目是否存在。查询统一带 `WHERE id=? AND owner_id=?`
- 字段：title、genre、style、language；创建时自动建 1 个 page（index=0、layout=2x2）和 4 个空 panel（index=0..3）

## 3. 角色 + 参考图（验收 D1）

- `POST /api/projects/{pid}/characters`、`GET`、`PATCH`、`DELETE`
- `POST /api/projects/{pid}/characters/{cid}/reference`：接收上传图片
  - 只接受 image/png、image/jpeg；非图片返回 415
  - **上限 10MB，超限返回 413 且错误信息明确写清限制**
  - 落盘后算 sha256、width/height（Pillow）、bytes，写入 asset 表（kind=reference），character.reference_asset_id 指向它
- 上传文件名必须重命名（uuid），禁止使用客户端原始文件名做路径

## 4. 文本 provider（薄适配器，不引入框架）

- `backend/app/providers/base.py`：`TextProvider` 抽象，方法 `complete_json(system, user, schema) -> dict`
- `backend/app/providers/openai_compat.py`：httpx 实现，打 OpenAI 兼容 `/chat/completions`，优先 `response_format={"type":"json_object"}`，服务不支持则回退到 prompt 约束 + JSON 提取
- `backend/app/providers/fake.py`：**测试专用**预置数据
- 依赖 `get_text_provider()`：环境变量 `TEXT_PROVIDER=mock|openai_compat`，默认 mock

## 5. 灵感生成（验收 B2、B3）

- `POST /api/projects/{id}/inspiration`：调用文本 provider，返回**恰好 3 个**候选
- 每个候选用 Pydantic 严格校验：title、logline（一句话梗概）、style_prompt（画风描述）、beats（**恰好 4 条**剧情节拍）
- 校验失败返回 502，body 写清「模型返回结构不合法」+ 原始错误摘要；**禁止返回空候选或部分候选**
- `POST /api/projects/{id}/inspiration/apply`：接收选中候选，写入 project.title / style，并把 4 个 beat 填进 page 的 4 个 panel 的 scene

## 6. 分镜生成（验收 C1、C2）

- `POST /api/projects/{id}/storyboard`：生成**恰好 4 个** panel，每个含 scene、action、expression、shot、dialogue
- 严格 Pydantic 校验：4 条、字段非空、dialogue ≤ 60 字
- **校验失败返回 502 且明确报错，绝不写入空 panel，绝不部分写入**（先校验后落库或全部回滚）
- 成功后写回 panel 表
- `GET /api/projects/{id}/storyboard`：返回当前 4 格

## 7. Skill 注入（本项目设计亮点，别省）

- 把已有的 `backend/app/skills/comic-panel-grammar/SKILL.md` 扩写成真正可用的分镜知识：四格结构（起-承-转-合）、镜头语言（远/中/近/特写各自适合什么）、表情与动作写法、台词长度约束、以及「四格必须有一个反转」
- `backend/app/skills/loader.py`：读取 SKILL.md，作为 system prompt 的一部分注入灵感/分镜生成
- `GET /api/skills`：列出可用 skill，让用户看到注入了什么

## 8. 测试（本次交付的核心证据）

`TEXT_PROVIDER=mock`，**一个外部网络调用都不许有**：

- 注册/登录/me 正常流 + 密码错误 401 + 重复邮箱 409
- **越权矩阵：用户 B 对用户 A 的 project 做 GET / PATCH / DELETE / 建角色 / 传参考图 / 生成灵感 / 生成分镜，全部返回 404**（每条单独断言）
- 灵感返回恰好 3 个、每个恰好 4 个 beats
- **故意让 mock 返回坏 JSON（缺字段、候选只给 2 个、panel 只给 3 个），断言返回 502 且数据库 panel 未被写入/改写**
- 参考图：正常上传；11MB 返回 413；非图片返回 415
- 上传文件名不含客户端原始名

## 完成标准（自己验证并报告）

1. `cd backend && uv run pytest -q` 全绿，报告实际测试条数和总耗时
2. `uv run --project backend ruff check backend` 通过
3. 报告越权矩阵实际断言了哪几条
4. 列出新增/修改文件清单
5. 报告为通过测试而做的任何妥协

## 禁止

- 不写真调外部 API 的测试
- 不引入 LangGraph / LangChain / Celery / Redis
- 不碰生图、worker、Playwright 合成
- 不 git commit / push
- 不要为了让测试过而放宽 Pydantic 校验

全程中文注释。
