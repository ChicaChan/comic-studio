# Phase 2 实施与验收报告

唯一实施规格为 `/tmp/phase2-spec.md`。未修改前端，保留 Phase 1 的表结构、鉴权与版本不可变触发器；未执行 Git 提交或推送。

## 实现

- 图片 provider 默认 mock，兼容生成和多图编辑接口使用 httpx；对 base64 响应解码后通过 Pillow 验证真实图片，统一按目标尺寸等比居中裁切。
- 独立 worker 以 `BEGIN IMMEDIATE` 和条件 `UPDATE … RETURNING` 原子领取任务，并在领取时约束每用户同时运行数量。调用前持久化 attempts；实际调用最多两次，两次失败后第三次领取直接终结，保留最后错误。
- 启动时将超过十分钟的 running 任务置为 failed。SIGTERM 取消当前 provider 等待，持久化失败结果后退出；测试同时覆盖回调路径和真实子进程信号。
- 单格和整页生成均支持幂等提交；整页跳过已有成功版本的格子。配额检查与入队使用同一个写事务，批量入队不会部分提交。额度严格使用 user.daily_quota，默认值 0 保持不变，生成前应显式分配正额度。
- 成功任务追加 panel_version，并切换本格 current_version_id；回滚只修改指针。台词 PATCH 不创建生成任务，也不覆盖图像历史。
- 合成使用 Jinja2、CSS Grid、HTML/CSS 气泡和真实 Playwright 截图。浏览器在应用生命周期内复用，图片通过数据 URI 内嵌；浏览器上下文离线并阻断请求。engine 不引用 HTTP 客户端或 LLM。
- 气泡检测读取真实 DOM 的 scrollHeight/clientHeight 和 scrollWidth/clientWidth；默认溢出报错，截断模式显示「台词截断」。默认横排，可选 vertical-rl，字体显式指定 Noto Sans CJK SC。
- 合成产物存入本地 storage，追加 page_render 及当时版本、台词、排版参数快照；下载必须鉴权并按资产所有者过滤。
- usage 返回实际调用次数、失败任务次数和 cost="unknown"。

## 测试方式

全部 provider 测试使用 mock 或 httpx.MockTransport。全局自动夹具阻断真实 HTTP 传输、DNS 和 socket 连接；真实 Chromium 只通过本地进程管道操作，合成测试继续使用禁网夹具。浏览器和中文字体复用环境中已有的本地文件，没有下载安装或调用外部服务。

并发抢任务测试在同一个真实迁移的 SQLite 文件中创建四个任务，构造两个独立 worker 协程，通过 asyncio.gather 同时消费。第一次 provider 调用必须等第二个 worker 也进入后才放行，确保有实际重叠。最终断言：调用恰好四次、四个任务均 succeeded、每项 attempts=1、恰好四条成功版本且分属四个格子。另测并发为 1 时两个领取操作只有一个成功，以及并发提交不能绕过每日配额。

最终验证结果：

- `cd backend && UV_OFFLINE=1 uv run pytest -q`：**125 passed，99.21 秒**，包括 Phase 1 原有的 90 项测试。
- 唯一 warning 来自既有 Passlib 依赖使用已弃用的 Python crypt 模块。
- `UV_OFFLINE=1 uv run --project backend ruff check backend`：**All checks passed!**

## 真实合成与 E7 数据库证据

离线脚本：`backend/scripts/verify_phase2.py`。实际执行命令：

```bash
cd backend
UV_OFFLINE=1 uv run python -m scripts.verify_phase2 \
  --browser /home/ubuntu/.agent-browser/browsers/chrome-155.0.8059.84/chrome
```

成功生成并用 Pillow 打开验证的 PNG：

`/home/ubuntu/comic-studio/data/phase2-verification/20261021T095749836234Z/comic-1600x1200.png`

真实格式 PNG，尺寸严格为 1600×1200；四次 mock provider 调用生成四张单格图，经过真实浏览器合成。资产原文件和 page_render 记录也已经写入。

证据目录中的 `report.json` 保存图片路径和恢复结果，`verification.db` 为独立验收数据库，不修改原有业务数据库。直接重新查询 SQLite 得到 E7 行：

```text
id=5
status=failed
attempts=1
error=任务中断，可能因服务重启
finished_at=2026-10-21 09:57:51.767277
```

该行最初被设为 running，started_at 为十一分钟前；实际执行 worker 启动入口后得到上述状态。数据库任务汇总为 succeeded=4、failed=1，没有 running 遗留。
