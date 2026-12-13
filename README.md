# comic-studio

中文优先、自托管的 AI 漫画工作台。支持从真实事件编排长短故事，也保留经典四格。

当前开发版本：`0.3.0`（待发布）。详见[更新记录](CHANGELOG.md)。

**事件故事（开发版）**：书架 → 从真实事件开始 → 精选报道或手动导入 → 拆镜、调整角色与镜头 → 出图 → 纵向长图 PNG。精选库是[带出处的编辑资料](docs/real-event-sources.md)，不是自动追踪热榜。手动导入需要自己填写来源、日期及至少两条事实，不抓取网页，不共享给其他账号；启用真实文本模型时会将素材提交给该服务。请先隐去个人信息。

事件故事按内容编排 2–16 镜，可插入、移除、前移、后移。每个镜头有稳定 ID；移除仅从阅读序列移出，不删除历史。初次使用先备份数据库并执行 `alembic upgrade head`（0007）。已有事件作品时禁止直接降级，以免遗失来源与顺序。所有真实镜头都从同一张已批准的主参考独立绘制，不会以上一镜为输入。换参考、撤销批准或编辑已批准的角色会清掉不一致的当前选择，历史图仍保留；不同参考的旧图不能混入当前作品。可把已批准的无对白成图用作它原本对应的镜头，不再重复生成。实际一致性仍需人工检查。

离线演示采用预编分镜；亲子自助餐有六张固定示意图。新导入事件按事实逐行拆镜。真实服务由文本模型按报道与改编边界编排，再由用户审核；整篇出图会计入所有缺图任务的额度。非四镜作品仅支持纵向 PNG，四镜作品仍可选其他画幅。

**经典四格**：灵感（三个候选）→ 审阅四格分镜 → 逐格出图 → 排版导出。

### 真正出图：用 GPT-Image-2.6 Sunburst 固定主参考

在自托管项目根目录的 `.env` 配置：

```dotenv
IMAGE_PROVIDER=openai_compat
IMAGE_BASE_URL=https://api.openai.com/v1
IMAGE_MODEL=gpt-image-2.6-sunburst
IMAGE_REFERENCE_MODE=edit
IMAGE_API_KEY=<填入自己的 OpenAI API 密钥>
```

按部署说明迁移并重启 API/worker。进入事件项目的「出图」，选择能看清主要人物的一镜，点「生成主参考样片」。它只使用一次图片生成，不自动重试；画面满意后点「批准并用作这一镜」，原图会直接用于对应镜头，不重复计费。仍可在「分镜 → 全篇主参考」上传自己的图片。其余镜头再用同一张参考独立绘制。只改对白可继续使用原画；改某镜动作或构图只需重绘该镜。未设置图片服务、未开编辑或供应商拒绝编辑时不改用纯文字绘图。默认 `mock` 仍可快速试排，但不会生成真实新插画。

该配置使用 [OpenAI Images API](https://developers.openai.com/api/docs/models/gpt-image-2.6-sunburst)，需要独立的 API 模型访问权限与计费；ChatGPT 订阅不包含自托管的 API 调用。适配器向上游请求 1024×1024 PNG，作品内部 768px 合成规格保持不变。请求和解析已用模拟 HTTP 验证，未发真实付费请求。

![真实生成的四格漫画](docs/images/demo-4panel.png)

> 上图是本项目真实产出的四格漫画（`gpt-image-2` 出图 + 确定性排版引擎叠加中文台词）。
> 画面里的中文气泡不是图像模型画的——模型被硬约束禁止绘制任何文字与气泡，台词由 HTML/CSS + Playwright 渲染后合成。文字不由图像模型生成；溢出由排版引擎检测，可修改台词后重新合成。

### 多图发布

在「合成与导出」选择「导出多图 ZIP」。解压后得到按当前分镜顺序编号的 `01.png`、`02.png` 等，每张为 1080 × 1080，并包含本镜已设置的对白和气泡。不需要先生成整页，也不调用生图 API。原长图及经典四格导出保持可用。


## 为什么值得自托管

| 别人的做法 | 本项目的做法 |
|---|---|
| 让图像模型直接画中文气泡 | 模型只画画面，中文台词由排版引擎叠加 |
| 状态存在框架的图里 | 数据库是唯一真源，重启不丢任务 |
| 锁定某个 SaaS，剧本上传到别人服务器 | 数据存储在本地；真实服务按需接收故事素材、画面描述和批准的参考图 |
| 「AI 能画出一致的角色」的模糊承诺 | 统一外形和参考图后逐镜复核，**不承诺实际生成结果完全一致** |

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

### 自托管更新

服务器首次安装发布型镜像和独立更新程序后，已指定的管理员可以在工坊内查看并确认更新。默认关闭；见[安装与升级说明](docs/in-app-update.md)。
