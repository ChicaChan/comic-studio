# 本地环境配置

## 推荐路径：Docker

需要 Docker Engine 和 Docker Compose v2。本地开发推荐在仓库根目录运行：

```bash
cp .env.example .env
docker compose -f deploy/docker-compose.yml up --build
```

后端镜像已经执行 `playwright install --with-deps chromium`，并安装 `fonts-noto-cjk` 中文字体；容器启动后可用下面的命令确认服务正常：

```bash
curl --fail http://localhost:8000/healthz
```

## 裸机开发

前置条件是 Python 3.12、[uv](https://docs.astral.sh/uv/) 和可用的系统包管理器。
下面的系统包命令以 Debian/Ubuntu 为例。在仓库根目录准备配置，然后安装 Python 依赖和 Chromium 二进制：

```bash
cp .env.example .env
cd backend
uv sync
uv run alembic upgrade head
uv run playwright install chromium
```

`playwright install chromium` 只下载浏览器本体。还必须以 sudo/root 安装 Chromium 的系统依赖：

```bash
uv run playwright install-deps chromium
```

这条命令会请求 sudo 权限；也可在 root 环境中执行。

中文排版还需要 `fonts-noto-cjk`，也需要 sudo：

```bash
sudo apt-get update
sudo apt-get install -y fonts-noto-cjk
```

无 sudo 时，可下载字体包并解包到用户目录，不需要修改系统字体目录：

```bash
task_font_dir=$(mktemp -d)
cd "$task_font_dir"
apt download fonts-noto-cjk
dpkg-deb -x ./fonts-noto-cjk_*.deb ./extracted
mkdir -p ~/.fonts
find ./extracted/usr/share/fonts -type f \( -name '*.otf' -o -name '*.ttc' \) \
  -exec cp {} "$HOME/.fonts/" \;
fc-cache -f
```

后续项目命令请回到仓库的 `backend` 目录执行。

## 无 sudo 应急方案（不推荐）

本轮实际环境曾将缺失依赖包解压到 `~/chromedeps/root`，通过
`/home/ubuntu/chromedeps/root/usr/lib/x86_64-linux-gnu` 加载共享库。
以下是 Ubuntu 24.04 / x86_64 环境的应急操作；其他发行版的包名和库目录可能不同。
先在 `backend` 目录查看当前 Playwright 的依赖列表：

```bash
uv run playwright install-deps --dry-run chromium
```

没有 sudo 时，在已有基础系统库的机器上下载本轮缺少的库并解包：

```bash
mkdir -p "$HOME/chromedeps/packages" "$HOME/chromedeps/root"
cd "$HOME/chromedeps/packages"
apt download \
  libatk1.0-0t64 libatk-bridge2.0-0t64 libatspi2.0-0t64 \
  libasound2t64 libasound2-data libcups2t64 \
  libavahi-client3 libavahi-common3 libavahi-common-data \
  libcairo2 libpango-1.0-0 libharfbuzz0b libgraphite2-3 \
  libdatrie1 libthai0 libthai-data libpixman-1-0 libxcb-render0 libxdamage1
for package in ./*.deb; do
  dpkg-deb -x "$package" "$HOME/chromedeps/root"
done
```

上面的列表记录的是本轮机器的缺包情况，不是所有系统的完整依赖集合。
仍有共享库缺失时，按 `playwright install-deps --dry-run chromium` 的输出补充对应包，
用同样方法解包。启动服务前回到仓库根目录，临时设置库搜索路径：

```bash
export LD_LIBRARY_PATH="$HOME/chromedeps/root/usr/lib/x86_64-linux-gnu${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
cd backend
uv run uvicorn app.main:app
```

这是绕过系统包管理的 workaround，不是正式部署方案；正式环境应使用 Docker 或以 sudo/root 安装 `playwright install-deps chromium`。

## 自检

在 `backend` 目录执行以下命令，确认中文字体和 Playwright 安装目标：

```bash
fc-list :lang=zh | head          # 必须非空
uv run playwright install --dry-run chromium
```

第一条结果必须非空，并应包含 Noto CJK 字体。第二条只列出浏览器版本与安装位置，
不会安装浏览器，也不能证明共享库齐备。完成安装后，可用以下本地冒烟检查实际启动浏览器：

```bash
uv run python - <<'PY'
import asyncio
from playwright.async_api import async_playwright

async def main():
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True, args=["--no-sandbox"])
        print("Chromium 启动成功")
        await browser.close()

asyncio.run(main())
PY
```

API 默认不会在启动阶段打开 Chromium，首次合成页面时才懒加载浏览器。
启动前可设置 `export RENDER_PREWARM_BROWSER=true` 尝试预热（默认 `false`）；
预热失败只记录 warning，不会阻止 API 启动，之后渲染时会再次尝试启动。
因此 `/healthz` 返回 200 表示 API 进程存活，不能据此判断渲染环境已经就绪。
