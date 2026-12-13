import { useState } from "react";
import type { Job, Panel } from "../lib/types";
import { AssetImage, Button, ErrorBanner, QueryError, Spinner } from "./ui";

function score(panel: Panel) {
  const subject = [panel.scene, panel.action, panel.shot].join(" ");
  return (
    (/双人|中景|半身|人物/.test(subject) ? 4 : 0) +
    (/主角|家长|孩子|服务员|同伴|朋友|机器人/.test(subject) ? 3 : 0) -
    (/纯道具|空镜|背影|手部特写|手机.{0,2}(特写|近景)|刻度.{0,4}特写/.test(
      subject,
    )
      ? 9
      : 0)
  );
}

export function ReferenceSample({
  panels,
  job,
  disabled,
  submitting,
  approving,
  error,
  submit,
  approve,
}: {
  panels: Panel[];
  job?: Job;
  disabled: boolean;
  submitting: boolean;
  approving: boolean;
  error: unknown;
  submit: (panelId: number, replaceJobId?: number) => void;
  approve: (jobId: number) => void;
}) {
  const [chosen, setChosen] = useState<number>();
  const candidates = panels.filter((p) =>
    [p.scene, p.action, p.expression, p.shot].every((field) => field.trim()),
  );
  const suggested = [...candidates].sort((a, b) => score(b) - score(a))[0];
  const selected =
    candidates.find((p) => p.id === (chosen ?? job?.panel_id)) ?? suggested;
  const source = panels.find((p) => p.id === job?.panel_id);
  const pending = job?.status === "queued" || job?.status === "running";
  const preview = job?.status === "succeeded" && job.candidate_asset_id != null;
  return (
    <section className="reference-sample" aria-label="生成主参考样片">
      <h3>先定角色：生成主参考样片</h3>
      <p>
        选一镜能看清主要人物五官和衣着的画面。先出一张无对白样片，满意后批准，再用同一图画其余镜头。
      </p>
      <label className="field mt-4">
        <span>样片取自</span>
        <select
          value={selected?.id ?? ""}
          disabled={disabled || pending}
          onChange={(e) => setChosen(Number(e.target.value))}
        >
          {candidates.map((panel) => (
            <option key={panel.id} value={panel.id}>
              第 {panel.index + 1} 镜 · {panel.scene.slice(0, 48)}
              {suggested?.id === panel.id ? "（推荐）" : ""}
            </option>
          ))}
        </select>
      </label>
      {selected && <p className="field-note mt-2">{selected.action}</p>}
      {job?.status === "failed" && (
        <ErrorBanner message="样片没生成成功" detail={job.error} />
      )}
      {pending && (
        <div className="mt-4">
          <Spinner
            label={job.status === "queued" ? "样片已排队" : "正在画一张样片"}
          />
        </div>
      )}
      {preview && (
        <div className="sample-preview">
          <AssetImage
            assetId={job.candidate_asset_id!}
            alt="待批准的无对白主参考样片"
            onOpen
          />
          <div>
            <strong>
              待批准 · {source ? `第 ${source.index + 1} 镜` : "来源镜头已移除"}
            </strong>
            <p className="field-note">
              确认人物和画风。批准后样片直接用在这镜，不会再花一次额度重复出图。
            </p>
            <Button
              disabled={disabled || !source}
              busy={approving}
              onClick={() => approve(job.id)}
            >
              批准并用作这一镜
            </Button>
          </div>
        </div>
      )}
      <div className="flex items-center flex-wrap gap-3 mt-4">
        <Button
          variant={preview ? "secondary" : "primary"}
          busy={submitting}
          disabled={disabled || pending || !selected}
          onClick={() => {
            if (
              selected &&
              window.confirm(
                "只提交 1 张无对白样片，会调用图片 API 并计入额度。继续？",
              )
            )
              submit(selected.id, job?.id);
          }}
        >
          {preview
            ? "重新生成主参考样片"
            : job?.status === "failed"
              ? "重试生成主参考样片"
              : "生成主参考样片"}
        </Button>
        <small className="muted">一次只画一张，不自动重试。</small>
      </div>
      <QueryError error={error} />
    </section>
  );
}
