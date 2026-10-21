# comic-studio

中文优先、自托管、专注「四格 / 短篇」的 AI 漫画工作台。

> 示例图占位：未来在这里放三张真实作品。

当前只完成 **Phase 0：工程骨架**：数据库、迁移、容器配置和健康检查。页面只显示项目名与探活结果；worker 是等待退出信号的占位进程。完整产品范围见 [P0 验收清单](docs/P0-acceptance.md)，其中的业务能力尚未实现。

## 60 秒启动操作

需要 Docker Engine 与 Docker Compose v2。在仓库根目录执行：

```bash
cp .env.example .env
docker compose -f deploy/docker-compose.yml up -d --build
curl --fail http://localhost:8000/healthz
```

打开 <http://localhost:5173>，页面通过同源 `/api/healthz` 探活。首次构建会下载 Python/Node 依赖和 Chromium，实际耗时取决于网络，不保证 60 秒内完成。骨架不需要模型密钥；未来启用鉴权前需设置 `SECRET_KEY`（至少 32 字节）。环境变量留空时使用代码默认值；模型密钥无默认值。

SQLite 数据保存在 `sqlite-data` 卷，上传素材预留在同一卷的 `assets/` 下；Noto CJK 字体由后端镜像安装，并通过 `noto-fonts` 卷挂载给后端与 worker。普通 `docker compose down` 保留数据，`down -v` 会删除卷。

## 三条架构铁律

1. **数据库是真源**：任务、状态与历史版本存入 SQLite WAL，框架只能是执行器；任务历史不交给框架 state 管理。
2. **确定性引擎不碰网络**：校验、排版、导出留在引擎；模型调用由独立 worker 经薄 provider 执行；中文台词由排版引擎后期叠加。
3. **隔离与历史由数据结构兜底**：查询必须带 `owner_id` 或经已鉴权的 `project_id`；版本只追加，回滚只切换当前指针。跨模型审查留到计划书规定的 P1。

## 本地开发

推荐使用 Docker 开发。后端浏览器系统依赖、中文字体、裸机安装与无 sudo 应急方案见
[本地环境配置指南](docs/LOCAL_SETUP.md)。API 默认不启动 Chromium，首次合成时才按需启动。

需要 Python ≥3.12、uv、Node.js ≥22 与 npm。`uv.lock` 与 `package-lock.json` 固定依赖版本。

```bash
cp .env.example .env
cd backend
uv sync
uv run alembic upgrade head
cd ../frontend
npm install
npm run build
cd ..
make dev
```

`make migrate` 迁移数据库，`make build` 构建镜像，`make up` 启动容器，`make test` 运行后端检查与前端构建。后端唯一 HTTP 路由是 `/healthz`，自动 API 文档也已关闭。

数据库结构、不可变历史与隔离边界见 [架构说明](docs/architecture.md)，实际验收记录与每表主键/外键/索引见 [Phase 0 交付报告](docs/Phase-0-report.md)。技能知识示例见 [四格分镜语法](backend/app/skills/comic-panel-grammar/SKILL.md)。许可为 [MIT](LICENSE)。
