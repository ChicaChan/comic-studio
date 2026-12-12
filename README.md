# comic-studio

中文优先、自托管、专注「四格 / 短篇」的 AI 漫画工作台。

当前版本：`0.1.0`（试用版）。详见[更新记录](CHANGELOG.md)。

自己做内容、自己发社媒的人需要的不是又一个聊天框，而是一条能反复走通的生产线：
**灵感（三个候选）→ 审阅四格分镜 → 逐格出图 → 排版导出**。

![真实生成的四格漫画](docs/images/demo-4panel.png)

> 上图是本项目真实产出的四格漫画（`gpt-image-2` 出图 + 确定性排版引擎叠加中文台词）。
> 画面里的中文气泡不是图像模型画的——模型被硬约束禁止绘制任何文字与气泡，台词由 HTML/CSS + Playwright 渲染后合成。文字不由图像模型生成；溢出由排版引擎检测，可修改台词后重新合成。

## 为什么值得自托管

| 别人的做法 | 本项目的做法 |
|---|---|
| 让图像模型直接画中文气泡 | 模型只画画面，中文台词由排版引擎叠加 |
| 状态存在框架的图里 | 数据库是唯一真源，重启不丢任务 |
| 锁定某个 SaaS，剧本上传到别人服务器 | 全部本地运行，只把画面描述发给模型服务 |
| 「AI 能画出一致的角色」的模糊承诺 | 明确量化：单页内 60–75% 认得出同一人，**不承诺跨页一致** |

## 当前能力

**P0 已完成并在真实环境验证**：单页四格直出。

- 灵感生成：一句话题材 → 恰好 3 个候选，每个恰好 4 个节拍（起承转合）
- 分镜编辑：逐格修改场景、动作、表情、镜头和台词。改台词不重绘；改画面描述只让对应格待重绘，图片历史可回选
- 逐格出图：图像服务走 OpenAI 兼容协议，薄适配器，换服务商只改环境变量
- 排版合成：CSS Grid 做 2×2，`writing-mode: vertical-rl` 支持竖排，气泡溢出由真实渲染尺寸检测
- 任务可靠性：数据库任务表 + 独立 worker，`BEGIN IMMEDIATE` 原子领取，SIGTERM 后中断任务标记失败可重试
- 多用户隔离：所有查询强制带 `owner_id` 或已鉴权的 `project_id`，越权一律 404
- 配额限流：每用户每日额度与并发上限，并发提交无法绕过

**还没做（P1）**：多页连载、角色一致性技术（LoRA / character reference）、局部重绘、社区模板、漫剧视频。

## 快速开始

需要 Docker Engine 与 Docker Compose v2。

```bash
git clone <本仓库地址> comic-studio && cd comic-studio
cp .env.example .env
```

编辑 `.env`，至少填这些：

```bash
# 图像服务（任何 OpenAI 兼容端点）
IMAGE_PROVIDER=openai_compat
IMAGE_BASE_URL=https://your-endpoint/v1
IMAGE_API_KEY=sk-...
IMAGE_MODEL=gpt-image-2

# 文本服务（写灵感与分镜，同样 OpenAI 兼容）
TEXT_PROVIDER=openai_compat
TEXT_BASE_URL=https://your-endpoint/v1
TEXT_API_KEY=sk-...
TEXT_MODEL=gpt-5.6-sol

# JWT 签名密钥，至少 32 字节随机值
SECRET_KEY=<openssl rand -base64 48>
```

```bash
docker compose -f deploy/docker-compose.yml up -d --build
curl --fail http://localhost:8000/healthz   # {"status":"ok"}
```

打开 <http://localhost:5173> 注册账号即可使用。首次构建会下载 Python/Node 依赖与 Chromium，耗时取决于网络。

不填密钥也能启动——provider 默认走 mock，前端全流程可点通，只是出的是占位图。

## 架构三条铁律

1. **数据库是真源**
   任务、状态与历史版本存入 SQLite（WAL），框架只能是执行器。不用框架 state 管理任务历史，因此进程重启、worker 崩溃都不会丢任务。

2. **确定性引擎不碰网络**
   校验、排版、导出留在引擎层；模型调用由独立 worker 经薄 provider 执行。中文台词永远由排版引擎叠加，不交给图像模型。

3. **隔离与历史由数据结构兜底**
   查询必须带 `owner_id` 或经已鉴权的 `project_id`；版本只追加，回滚只切换当前指针。数据库触发器阻止对历史版本的 UPDATE / DELETE / REPLACE。

详见 [架构说明](docs/architecture.md)。

## 关于角色一致性（重要）

这是 AI 漫画最难的部分，本项目不粉饰：

| 范围 | 实测表现 |
|---|---|
| 单页内 4 格，能认出是同一角色 | 约 60–75% |
| 同页内发型、服装、配色全部稳定 | 约 40–60% |
| 跨页保持同一角色 | 约 20–40%，**P0 不作为产品承诺** |

产品因此只承诺**单页内一致性**。要真正解决需要 LoRA 微调或 character reference 技术，属于 P1。

## 技术栈

**后端**：FastAPI + Uvicorn、Pydantic v2、SQLAlchemy 2.x async + Alembic、SQLite WAL、httpx、Pillow、Playwright + Jinja2、passlib + python-jose、loguru
**前端**：React 19 + Vite + TypeScript + Tailwind + shadcn/ui + @tanstack/react-query + react-router
**部署**：Docker Compose、uv、ruff、pytest、Noto Sans CJK SC

**刻意不用**：LangGraph / LangChain / CrewAI（状态真源在数据库，引入框架会制造两套状态）、Celery + Redis（P0 单机 SQLite 够用）、ComfyUI / 本地 SD（不做本地推理）。

## 开发与测试

```bash
cd backend && uv sync && uv run alembic upgrade head
cd ../frontend && npm install && npm run build
cd .. && make dev          # 同时起后端与前端
make test                  # 后端测试 + 前端构建
```

后端 **163 项测试**，全部走 mock，不产生任何外部网络请求：

```bash
cd backend && uv run pytest -q        # 163 passed
uv run --project backend ruff check backend
```

裸机开发需要 Chromium 系统依赖与中文字体，无 sudo 环境的应急方案见
[本地环境配置指南](docs/LOCAL_SETUP.md)。API 默认不启动浏览器，首次合成时才按需启动。

## 文档

- [P0 验收清单](docs/P0-acceptance.md) — 26 条可验证的验收标准
- [漫画工坊 v2：新手路径与格式扩展](docs/studio-v2.md)
- [四步工作台重构与下一步](docs/workspace-refactor.md)
- [架构说明](docs/architecture.md) — 表结构、不可变历史、隔离边界
- [本地环境配置](docs/LOCAL_SETUP.md) — Docker / 裸机 / 无 sudo 应急
- [四格分镜语法](backend/app/skills/comic-panel-grammar/SKILL.md) — 注入模型的编剧知识
- 各阶段交付报告：[Phase 0](docs/Phase-0-report.md) / [Phase 1](docs/Phase-1-report.md) / [Phase 2](docs/Phase-2-report.md) / [Phase 3](docs/phase3-frontend-report.md)

## 合规提示

中国《人工智能生成合成内容标识办法》自 2025 年 9 月 1 日起施行，要求对 AI 生成内容进行标识。本项目在产物中预留了标识位，发布到公开平台时请遵守所在平台的标注要求。

## 许可证

[MIT](LICENSE)。用它做什么内容、发到哪个平台、怎么变现，都是你自己的事。
