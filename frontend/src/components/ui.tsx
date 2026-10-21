import { useEffect, useId, useRef, useState } from "react";
import type {
  ButtonHTMLAttributes,
  InputHTMLAttributes,
  ReactNode,
} from "react";
import { useQuery } from "@tanstack/react-query";
import { api, ApiError, detailText } from "../lib/api";
import type { JobStatus } from "../lib/types";

export function ErrorBanner({
  message,
  detail,
}: {
  message: string;
  detail?: unknown;
}) {
  return (
    <div className="error-banner" role="alert">
      <strong>{message}</strong>
      {detail != null && <pre>{detailText(detail)}</pre>}
    </div>
  );
}
export function QueryError({ error }: { error: unknown }) {
  if (!error) return null;
  return (
    <ErrorBanner
      message={error instanceof Error ? error.message : "请求未能完成"}
      detail={error instanceof ApiError ? error.detail : undefined}
    />
  );
}
export function Spinner({ label = "处理中" }: { label?: string }) {
  return (
    <span className="inline-flex items-center gap-2" role="status">
      <span className="spinner" aria-hidden="true" />
      {label}
    </span>
  );
}
export function Button({
  children,
  busy,
  variant = "primary",
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & {
  busy?: boolean;
  variant?: "primary" | "secondary" | "ghost" | "danger";
}) {
  return (
    <button
      type="button"
      {...props}
      disabled={busy || props.disabled}
      aria-busy={busy}
      className={`btn btn-${variant} ${props.className ?? ""}`}
    >
      {busy ? <Spinner label="处理中…" /> : children}
    </button>
  );
}
export function Field({
  label,
  hint,
  ...props
}: InputHTMLAttributes<HTMLInputElement> & { label: string; hint?: string }) {
  const id = useId();
  return (
    <label className="field" htmlFor={id}>
      <span>{label}</span>
      <input id={id} {...props} />
      {hint && <small>{hint}</small>}
    </label>
  );
}
export function Section({
  step,
  title,
  description,
  action,
  children,
  id,
}: {
  step: string;
  title: string;
  description?: string;
  action?: ReactNode;
  children: ReactNode;
  id?: string;
}) {
  return (
    <section id={id} className="work-section">
      <div className="section-heading">
        <div className="flex items-start gap-3">
          <span className="step">{step}</span>
          <div>
            <h2>{title}</h2>
            {description && <p>{description}</p>}
          </div>
        </div>
        {action}
      </div>
      {children}
    </section>
  );
}
export function Skeleton({ count = 1 }: { count?: number }) {
  return (
    <div className="space-y-3" role="status" aria-label="正在加载">
      {Array.from({ length: count }, (_, i) => (
        <div key={i} className="skeleton" />
      ))}
    </div>
  );
}
export function EmptyState({
  title,
  children,
}: {
  title: string;
  children: ReactNode;
}) {
  return (
    <div className="empty-state">
      <div className="empty-symbol" aria-hidden="true">
        ✦
      </div>
      <h3>{title}</h3>
      <div>{children}</div>
    </div>
  );
}
export function Modal({
  title,
  onClose,
  children,
}: {
  title: string;
  onClose: () => void;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  useEffect(() => {
    const dialog = ref.current;
    dialog?.showModal();
    return () => dialog?.close();
  }, []);
  return (
    <dialog
      ref={ref}
      aria-labelledby={titleId}
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
      onClick={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <div className="modal-content">
        <div className="flex items-center justify-between gap-4 mb-6">
          <h2 id={titleId}>{title}</h2>
          <Button variant="ghost" onClick={onClose} aria-label="关闭对话框">
            关闭 ×
          </Button>
        </div>
        {children}
      </div>
    </dialog>
  );
}

export const statusLabels: Record<JobStatus, string> = {
  queued: "排队中",
  running: "生成中",
  succeeded: "成功",
  failed: "失败",
};
export function StatusBadge({ status }: { status?: JobStatus }) {
  return (
    <span className={`status status-${status ?? "idle"}`}>
      <span aria-hidden="true">●</span>
      {status ? statusLabels[status] : "待生成"}
    </span>
  );
}

export function AssetImage({
  assetId,
  alt,
  className = "",
  onOpen,
}: {
  assetId: number;
  alt: string;
  className?: string;
  onOpen?: boolean;
}) {
  const query = useQuery({
    queryKey: ["asset", assetId],
    queryFn: ({ signal }) => api.asset(assetId, signal),
    staleTime: Infinity,
  });
  const [url, setUrl] = useState("");
  useEffect(() => {
    if (!query.data) return;
    const objectUrl = URL.createObjectURL(query.data);
    setUrl(objectUrl);
    return () => URL.revokeObjectURL(objectUrl);
  }, [query.data]);
  if (query.isPending || (!url && !query.isError))
    return (
      <div className={`image-placeholder ${className}`}>
        <Spinner label="加载图片…" />
      </div>
    );
  if (query.isError)
    return (
      <div className={className}>
        <QueryError error={query.error} />
        <Button variant="ghost" onClick={() => void query.refetch()}>
          重新加载图片
        </Button>
      </div>
    );
  const picture = (
    <img src={url} alt={alt} className={className} loading="lazy" />
  );
  return onOpen ? (
    <a
      href={url}
      target="_blank"
      rel="noreferrer"
      title="在新标签页查看完整图片"
    >
      {picture}
    </a>
  ) : (
    picture
  );
}
