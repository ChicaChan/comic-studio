import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../lib/api";
import { formatDate, keys } from "../lib/queries";
import type { Job, Panel } from "../lib/types";
import {
  AssetImage,
  Button,
  EmptyState,
  ErrorBanner,
  QueryError,
  Skeleton,
  Spinner,
  StatusBadge,
} from "./ui";

export function GenerationCard({
  panel,
  job,
  projectId,
  onGenerate,
  busy = false,
  disabled = false,
  anchor,
}: {
  panel: Panel;
  job?: Job;
  projectId: number;
  onGenerate?: () => void;
  busy?: boolean;
  disabled?: boolean;
  anchor?: { id: number | null; disabled: boolean; use: () => void };
}) {
  const [expanded, setExpanded] = useState(false);
  const client = useQueryClient();
  const versions = useQuery({
    queryKey: keys.versions(projectId, panel.id),
    queryFn: ({ signal }) => api.versions.list(projectId, panel.id, signal),
  });
  const selected = versions.data?.find(
    (version) => version.id === panel.current_version_id,
  );
  const active = job?.status === "queued" || job?.status === "running";
  const selectVersion = useMutation({
    mutationFn: (versionId: number) =>
      api.versions.select(projectId, panel.id, versionId),
    onSuccess: async () => {
      await Promise.all([
        client.invalidateQueries({ queryKey: keys.storyboard(projectId) }),
        client.invalidateQueries({
          queryKey: keys.versions(projectId, panel.id),
        }),
      ]);
    },
  });
  const history = (
    <div className="version-list">
      <QueryError error={versions.error} />
      {versions.isPending ? (
        <Skeleton />
      ) : versions.data?.length ? (
        [...versions.data].reverse().map((version) => (
          <div
            className={`version-item ${version.id === panel.current_version_id ? "version-current" : ""}`}
            key={version.id}
          >
            <div className="version-image">
              {version.asset_id !== null ? (
                <AssetImage
                  assetId={version.asset_id}
                  alt={`第 ${panel.index + 1} 格版本 ${version.id} 缩略图`}
                />
              ) : (
                <span>无图片</span>
              )}
            </div>
            <div className="version-copy">
              <strong>版本 #{version.id}</strong>
              <span>{formatDate(version.created_at)}</span>
              <small className="muted">
                {version.model === "approved-reference"
                  ? "已批准的参考原图"
                  : version.model}
              </small>
              {anchor && (version.reference_asset_id ?? null) !== anchor.id && (
                <small className="muted">不同主参考 · 仅可查看</small>
              )}
            </div>
            {version.status === "succeeded" && (
              <Button
                variant={
                  version.id === panel.current_version_id
                    ? "ghost"
                    : "secondary"
                }
                disabled={
                  version.id === panel.current_version_id ||
                  selectVersion.isPending ||
                  Boolean(
                    anchor &&
                    (version.reference_asset_id ?? null) !== anchor.id,
                  ) ||
                  disabled ||
                  active
                }
                busy={
                  selectVersion.isPending &&
                  selectVersion.variables === version.id
                }
                onClick={() => selectVersion.mutate(version.id)}
              >
                {version.id === panel.current_version_id
                  ? "正在使用"
                  : "切回这个版本"}
              </Button>
            )}
            {version.error && (
              <ErrorBanner message="此版本生成失败" detail={version.error} />
            )}
          </div>
        ))
      ) : (
        !versions.isError && (
          <EmptyState title="还没有生成版本">
            <p>第一张画面生成后，历史版本会显示在这里。</p>
          </EmptyState>
        )
      )}
      <QueryError error={selectVersion.error} />
    </div>
  );

  return (
    <article className="generation-row">
      <div className="generation-main">
        <div className="generation-info">
          <span className="panel-number">
            {String(panel.index + 1).padStart(2, "0")}
          </span>
          <div>
            <h3>第 {panel.index + 1} 格</h3>
            <p>{panel.scene || "尚未填写场景"}</p>
          </div>
        </div>
        <StatusBadge
          status={job?.status ?? (selected ? "succeeded" : undefined)}
        />
      </div>
      {job?.status === "failed" && (
        <ErrorBanner
          message="此格生成失败"
          detail={job.error || "后端未提供失败原因。"}
        />
      )}
      <div className="generated-preview">
        {selected?.asset_id !== null && selected?.asset_id !== undefined ? (
          <AssetImage
            key={selected.asset_id}
            assetId={selected.asset_id}
            alt={`第 ${panel.index + 1} 格当前画面`}
            onOpen
            className="panel-image"
          />
        ) : (
          <div className="image-placeholder">
            {active ? (
              <Spinner
                label={
                  job.status === "running"
                    ? "正在生成画面…"
                    : "排队中，等待执行…"
                }
              />
            ) : versions.isPending ? (
              <Spinner label="读取画面…" />
            ) : (
              "生成成功的图像将在这里显示"
            )}
          </div>
        )}
      </div>
      <QueryError error={versions.error} />
      {versions.isError && (
        <Button variant="ghost" onClick={() => void versions.refetch()}>
          重新读取图片版本
        </Button>
      )}
      <div className="generation-actions">
        <Button
          variant="secondary"
          onClick={onGenerate}
          busy={busy}
          disabled={disabled || active}
        >
          {job?.status === "failed"
            ? "重试这一格"
            : selected
              ? "重绘这一格"
              : "绘制这一格"}
        </Button>
        <Button
          variant="ghost"
          onClick={() => setExpanded((value) => !value)}
          aria-expanded={expanded}
        >
          {expanded ? "收起版本历史 −" : "版本历史 +"}
        </Button>
        {anchor?.id != null && !selected && (
          <Button
            variant="ghost"
            disabled={anchor.disabled || active}
            onClick={anchor.use}
          >
            用主参考原图作此镜
          </Button>
        )}
        {job && <span className="muted text-xs">调用 {job.attempts} 次</span>}
      </div>
      {expanded && history}
    </article>
  );
}
