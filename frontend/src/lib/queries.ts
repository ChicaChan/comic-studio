export const keys = {
  projects: ["projects"] as const,
  project: (id: number) => ["project", id] as const,
  characters: (id: number) => ["characters", id] as const,
  storyboard: (id: number) => ["storyboard", id] as const,
  jobs: (id: number) => ["jobs", id] as const,
  versions: (id: number, panelId?: number) =>
    panelId === undefined
      ? (["versions", id] as const)
      : (["versions", id, panelId] as const),
  usage: ["usage"] as const,
};
export function formatDate(value?: string | null) {
  if (!value) return "接口未提供创建时间";
  // SQLite 返回的无时区时间按后端约定解释为 UTC。
  const date = new Date(
    /(?:Z|[+-]\d{2}:\d{2})$/.test(value) ? value : `${value}Z`,
  );
  return Number.isNaN(date.getTime())
    ? "时间格式不可识别"
    : date.toLocaleString("zh-CN", { hour12: false });
}
