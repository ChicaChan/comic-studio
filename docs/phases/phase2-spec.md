# Phase 2：生成任务 + 确定性合成引擎

Phase 1 已完成（90 项测试通过）。本阶段做 P0 剩余的后端闭环，验收条目：**E1-E7、F1-F7（部分）、G1、G2**。

**不碰前端页面**（Phase 3 专门做）。

## 1. 图像 provider（薄适配器）

- `backend/app/providers/base.py` 增加 `ImageProvider` 抽象：
  - `generate(prompt, size) -> bytes`
  - `edit(prompt, image: bytes, references: list[bytes]) -> bytes`
- `backend/app/providers/openai_compat_image.py`：httpx 打 OpenAI 兼容 `/v1/images/generations` 和 `/v1/images/edits`
  - 支持 `response_format=b64_json`（该服务默认返回 base64）
  - **必须自己校验返回 bytes 是真的图片**（用 Pillow 打开验证），不是错误页 HTML
  - **尺寸不信任 API**：请求的 size 可能被忽略，拿回来后按目标宽高做等比裁切
- `backend/app/providers/fake_image.py`：测试专用，用 Pillow 生成纯色带文字的占位图
- `get_image_provider()`：`IMAGE_PROVIDER=mock|openai_compat`，默认 mock

## 2. Worker（这是本阶段最关键的可靠性部分）

- `backend/app/worker/main.py`：独立进程，循环取任务
- 取任务必须原子：SQLite 用 `BEGIN IMMEDIATE` + `UPDATE ... WHERE id=(SELECT ...) AND status='queued'`，**不允许两个 worker 拿到同一任务**
- 任务状态机：`queued → running → succeeded | failed`
- 每次尝试写入 `attempts`，超过 2 次判 `failed` 并记录最后错误
- **启动恢复（验收 E7）**：进程启动时，把所有 `status='running'` 且 `started_at` 早于 10 分钟前的任务标记为 `failed`，错误写「任务中断，可能因服务重启」。**绝不能留在 running**
- 优雅退出：收到 SIGTERM 时先把当前任务标 `failed` 再退出

## 3. 生成任务 API（验收 E1-E6）

- `POST /api/projects/{pid}/panels/{panel_id}/generate`：创建 1 个生成任务
  - **必须带 `Idempotency-Key` 头**（或 body 字段）。同一 key 重复提交返回**同一个** job，不新建（验收 E4）
  - 返回 job_id，状态 queued
- `POST /api/projects/{pid}/generate`：一次创建 4 个任务（只给还没有成功版本的格子建）
- `GET /api/projects/{pid}/jobs`：返回该项目全部任务状态（验收 E1/E2，前端靠它轮询）
- `POST /api/projects/{pid}/panels/{panel_id}/regenerate`：**只重绘这一格**，不影响其他格（验收 E3）
- 每个成功任务写一条 `panel_version`，并把 `panel.current_version_id` 指向它
- `GET /api/projects/{pid}/panels/{panel_id}/versions`、`POST .../versions/{vid}/select`：**版本回滚**（验收 F5，注意触发器禁止 UPDATE，所以「切当前版本」只能改 panel.current_version_id，不能改 panel_version）
- `GET /api/usage`：返回当前用户调用次数、失败次数、估算费用；provider 不返回价格时返回 `"cost": "unknown"`（验收 G1）
- 配额：生成前检查 `user.daily_quota` 与并发上限（同时 running 的任务数），超限返回 429 并写清限额（验收 G2）

## 4. 确定性合成引擎（验收 F1-F3）

目录 `backend/app/engine/`，**这一层不许发网络请求、不许调 LLM**：

- `layout.py`：把 4 个 panel 的图 + 台词渲染成 1600×1200 PNG
  - 用 Jinja2 模板 + Playwright 截图
  - CSS Grid 做 2×2，格间留白 + 粗黑边框
  - **气泡用 HTML/CSS 画**，中文竖排用 `writing-mode: vertical-rl` 作为可选项，P0 默认横排
  - **Playwright 必须复用 browser 实例**（模块级单例 + 启动时创建、关闭时释放），不能每次渲染起一个新 Chromium
  - 字体：CSS 里显式指定 `Noto Sans CJK SC`
- `bubble.py`：**气泡溢出检测（验收 F3）**
  - 计算台词在给定字号/气泡宽度下的实际渲染尺寸
  - 超出气泡容量 → 抛 `DialogueOverflowError`，或截断并在图角加「台词截断」标记。**由参数控制，默认抛错**
  - 在 DOM 里量真实尺寸（用 Playwright `evaluate` 读 `scrollHeight/clientHeight`），不要用字符数估算
- `export.py`：输出 PNG 到 storage，写 `page_render` 记录，返回 asset
- `POST /api/projects/{pid}/compose`：触发合成，返回 render asset
- `GET /api/assets/{aid}`：鉴权后下载；**只允许访问自己的 asset**
- **改台词不重新生图（验收 F4）**：`PATCH /api/projects/{pid}/panels/{panel_id}` 只改 dialogue 字段，前端再调 compose 即可

## 5. 测试（继续全 mock，禁止外网）

必须覆盖：
- 幂等：同一 Idempotency-Key 提交两次，job 只有一条
- **两个 worker 并发抢同一批任务，每个任务只被执行一次**（构造 2 个 worker 协程并发跑）
- E7：手工把一条 job 置为 running + 旧 started_at，启动 worker，断言它变成 failed 而不是留在 running
- 失败重试：mock provider 抛异常两次，第 3 次判 failed，attempts==2
- 越权：用户 B 对用户 A 的 panel 生成/重绘/查看版本/下载 asset 全部 404
- 配额：把 daily_quota 设为 1，第二次生成返回 429
- 合成：4 张占位图 → 输出 PNG，**用 Pillow 打开断言尺寸正好 1600×1200**
- 气泡溢出：给一段超长台词，断言默认抛错；给正常台词，断言成功
- 版本回滚：重绘后 current_version_id 变化，select 旧版本后回到旧的值
- **合成层不发网络请求**：给 engine 测试装一个 socket 禁用的 fixture

## 完成标准（自己验证并报告）
1. `cd backend && uv run pytest -q` 全绿，报告条数与耗时
2. `uv run --project backend ruff check backend` 通过
3. 实际合成一张 1600×1200 PNG 并把路径贴出来（用 mock 占位图即可）
4. 报告并发抢任务的测试是怎么构造的、断言了什么
5. 报告 E7 恢复逻辑实际执行后数据库里那行的最终状态

## 禁止
- 不写真调外部 API 的测试
- 不碰前端
- 不引入 Celery/Redis/LangGraph
- 不 git commit / push
- 不为了让测试过而放宽校验
- 合成引擎里不许出现 httpx / requests 调用

全程中文注释。
