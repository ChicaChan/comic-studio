import { useMutation } from "@tanstack/react-query";
import { api } from "../lib/api";
import { Button, QueryError } from "./ui";

export function DownloadButton({
  assetId,
  title,
}: {
  assetId: number;
  title: string;
}) {
  const download = useMutation({
    mutationFn: () => api.asset(assetId),
    onSuccess: (blob) => {
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `${title.replace(/[\\/:*?"<>|]/g, "_") || "漫画页面"}.png`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      // 下载开始后再释放地址，兼容浏览器异步读取下载内容。
      window.setTimeout(() => URL.revokeObjectURL(url), 30_000);
    },
  });
  return (
    <div className="mt-4">
      <Button onClick={() => download.mutate()} busy={download.isPending}>
        ↓ 下载 PNG
      </Button>
      <QueryError error={download.error} />
    </div>
  );
}
