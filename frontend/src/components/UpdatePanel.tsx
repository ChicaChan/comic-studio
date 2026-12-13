import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { api } from "../lib/api";
import { Button, Modal, QueryError } from "./ui";

const labels = {
  idle: "",
  preparing: "正在下载新版镜像。此时可以继续创作。",
  draining: "正在等待现有出图任务完成，暂时停止新任务和作品写入。",
  installing: "数据已备份，正在安装新版。页面可能短暂断开。",
  rolling_back: "更新未通过检查，正在恢复旧版。",
  recovery_required: "没有成功自动恢复。请管理员查看服务器日志，不要重复提交。",
  done: "更新完成。重新加载网页即可开始使用。",
  failed: "上次更新未完成，工坊保留在旧版本。",
  checking_error: "暂时无法检查发布源，工坊不受影响。",
};

export function UpdatePanel() {
  const [open, setOpen] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const report = useQuery({
    queryKey: ["studio-updates"],
    queryFn: ({ signal }) => api.updateStatus(signal),
    refetchInterval: (query) => open && query.state.data?.enabled ? 4000 : false,
    retry: false,
  });
  const data = report.data;
  const submit = useMutation({
    mutationFn: api.confirmUpdate,
    onSuccess: () => {
      setConfirm(false);
      void report.refetch();
    },
  });
  if (!data) return null;
  if (!data.enabled) return <span>版本 {data.current}</span>;
  const busy = data.queued || submit.isPending ||
    ["preparing", "draining", "installing", "rolling_back", "recovery_required"].includes(data.phase);
  return (
    <>
      <Button variant="ghost" onClick={() => {
        setOpen(true);
        setConfirm(false);
        submit.reset();
        void report.refetch();
      }}>
        版本 {data.current}{data.available && !busy ? " · 有新版" : ""}
      </Button>
      {open && (
        <Modal title="工坊更新" onClose={() => setOpen(false)}>
          <p>当前版本：{data.current}{data.available ? ` · 可用版本：${data.available}` : ""}</p>
          <p className="muted mt-2" role="status">
            {data.queued ? "已提交，等待服务器接收。" :
              report.isError && busy ? "暂时无法连接，更新恢复后会继续检查。" :
                labels[data.phase] || (data.available ? "你可以选择什么时候安装。" : "没有可用的新版本。")}
          </p>
          <QueryError error={submit.error} />
          {confirm && data.available && !busy ? (
            <>
              <p className="muted mt-4">服务器会先等出图结束、备份数据库，再重启工坊。请先保存手头的编辑。</p>
              <div className="flex flex-wrap gap-3 mt-4">
                <Button onClick={() => submit.mutate(data.available!)}>确认更新到 {data.available}</Button>
                <Button variant="ghost" onClick={() => setConfirm(false)}>取消</Button>
              </div>
            </>
          ) : (
            <div className="flex flex-wrap gap-3 mt-4">
              {data.available && !busy && <Button onClick={() => setConfirm(true)}>准备更新</Button>}
              {data.phase === "done" && <Button onClick={() => window.location.reload()}>重新加载网页</Button>}
              <Button variant="secondary" onClick={() => void report.refetch()} busy={report.isFetching}>刷新状态</Button>
            </div>
          )}
        </Modal>
      )}
    </>
  );
}
