import { useMutation } from "@tanstack/react-query";
import { api } from "../lib/api";
import { Button, QueryError } from "./ui";

export function comicFilename(title: string, extension: string) {
  return `${title.replace(/[\\/:*?"<>|]/g, "_").trim() || "漫画"}${extension}`;
}

export function saveFile(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  // 下载开始后再释放地址，兼容浏览器异步读取下载内容。
  window.setTimeout(() => URL.revokeObjectURL(url), 30_000);
}

export function DownloadButton({
  assetId,
  title,
}: {
  assetId: number;
  title: string;
}) {
  const download = useMutation({
    mutationFn: () => api.asset(assetId),
    onSuccess: (blob) => saveFile(blob, comicFilename(title, ".png")),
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
