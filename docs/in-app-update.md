# 工坊内更新（自托管 Linux / Docker Compose）

关闭状态是默认值，普通源码开发或 Docker Compose 运行方式不变。更新仅支持此仓库 `ChicaChan/comic-studio` 发布的、带 `comic-release.json` 的稳定版本。只合并到 master 不会触发安装；管理员必须点确认。

## 首次开通（在服务器操作一次）

1. 先备份原有 SQLite 数据库、素材卷及 `.env`。确认原容器的 Compose 项目名：`docker compose ls`。用**同一个项目名**保留数据库和素材卷，原部署用默认配置通常为 `deploy`；不要执行 `down -v`。
2. 查询已有管理员账号的真实数字 ID（登入工坊后受鉴权的 `GET /api/auth/me` 返回 `id`）。把该 ID 写入服务器项目根目录 `.env` 的 `UPDATE_ADMIN_USER_ID`。不要猜测 ID，不要设给陌生账号。
3. 项目的目录、Compose 文件及 `.env` 必须只能由信任的服务器管理员修改；更新程序作为 Docker 管理员运行。先确保 Docker Compose 支持 `--wait`；当前发布工作流构建 Linux amd64 镜像。若 GHCR 包不是公开的，先让宿主机的 root Docker 凭据具备包的只读拉取权限。不要把发布密钥交给工坊。
4. 从**已包含此功能的可信源码**安装宿主机脚本与 systemd 单元。例：项目已安装到 `/opt/comic-studio`，下列命令从项目根运行：

   ```sh
   sudo install -d -m 700 /opt/comic-studio-updater /var/lib/comic-studio-updater
   sudo install -m 600 deploy/updater/update.py /opt/comic-studio-updater/update.py
   sudo install -m 644 deploy/updater/comic-studio-updater.{service,timer} /etc/systemd/system/
   printf 'COMIC_CHECKOUT=/opt/comic-studio\nCOMIC_PROJECT=deploy\n' | sudo tee /etc/comic-studio-updater.conf >/dev/null
   # FIRST_TAG 必须换成已由发布工作流产出镜像与发布清单的版本。
   sudo python3 /opt/comic-studio-updater/update.py --checkout /opt/comic-studio --project deploy --bootstrap FIRST_TAG
   sudo systemctl daemon-reload
   sudo systemctl enable --now comic-studio-updater.timer
   ```

   现有部署切换到预构建镜像时，要等正在出图的任务结束，再做首次切换。首次开通不是日常一键更新；务必先留自己的可恢复备份。使用独立的远程 API 域名或自定义容器的部署需先核对兼容性，发布镜像默认使用同源 `/api`。

## 以后怎么做

- 维护者在 CI 通过后从 master 上打与前后端版本一致的标签，例如 `v0.3.0`。GitHub Actions 先构建并上传两张带版本标签的镜像，然后发布包含两个不可变镜像摘要的正式 Release。仅有 Git tag 或没有发布清单的 Release 不会出现在工坊里。
- 工坊底部点 **版本 → 准备更新 → 确认更新**。宿主机约每 30 秒读取一次请求，约每 15 分钟检查一次新版本。工坊没有 Docker Socket、Shell 或 SSH 权限，也不接收用户传入的仓库、命令或镜像路径。
- 更新前先拉取镜像；进入维护后暂停新写入、等待已排队或正在出图的任务完成、备份 SQLite，再应用新版。新版健康检查不通过时尝试恢复备份和旧镜像。若自动恢复失败，保持维护状态并提示管理员；排除故障后可由宿主机管理员用同一条脚本命令加 `--recover` 再试。先看 `sudo journalctl -u comic-studio-updater -n 100`，保留 `/var/lib/comic-studio-updater/backups`，不要删除卷。备份不会自动清理，定期把已不用的备份转移到受控存储。
- 更新只替换应用镜像，不自动更新 host updater、Compose 编排或反代配置。未来涉及这几项的版本，需要维护者先按发布说明做一次宿主机升级。
- 停止此功能：管理员可禁用 timer，并将应用的 `UPDATE_ADMIN_USER_ID` 设回 0。不要在正在安装或回滚时停服务；先等它收尾。
