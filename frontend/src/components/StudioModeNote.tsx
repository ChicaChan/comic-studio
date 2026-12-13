import { useQuery } from "@tanstack/react-query";
import { api } from "../lib/api";

export function StudioModeNote() {
  const { data } = useQuery({
    queryKey: ["studio-capabilities"],
    queryFn: ({ signal }) => api.capabilities(signal),
    staleTime: 60_000,
  });
  if (!data || (data.images !== "demo" && data.text !== "demo")) return null;
  const note =
    data.images === "demo" && data.text === "demo"
      ? "采用预写分镜。「亲子自助餐」与《最后一条》提供固定示意图，其余画面用占位图。改字可试排，不会生成新插画。"
      : data.images === "demo"
        ? "图片为演示占位，分镜仍由已配置的文字服务生成。"
        : "分镜为演示样例，图片仍由已配置的图像服务生成。";
  return (
    <aside className="studio-mode-note" aria-label="当前生成模式">
      <strong>演示模式</strong> <span>{note}</span>
    </aside>
  );
}
