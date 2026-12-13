import type { Panel, PanelContent, SequenceEdit } from "../lib/types";
import { PanelEditor } from "./PanelEditor";

export function ShotSequence({
  panels,
  drafts,
  change,
  save,
  busy,
  savingId,
  edit,
}: {
  panels: Panel[];
  drafts: Record<number, PanelContent>;
  change: (id: number, content: PanelContent) => void;
  save: (panel: Panel, content: PanelContent) => void;
  busy: boolean;
  savingId?: number;
  edit: (input: SequenceEdit) => void;
}) {
  const expected = panels.map((p) => p.id);
  const locked = busy || Object.keys(drafts).length > 0;
  return (
    <ol className="shot-list">
      {panels.map((panel, i) => {
        const draft = drafts[panel.id] ?? panel;
        function send(operation: SequenceEdit["operation"]) {
          if (
            operation === "remove" &&
            !window.confirm(
              "从故事中移除第 " +
                (i + 1) +
                " 镜？其余镜头和画面不变。此操作无法撤回。",
            )
          )
            return;
          edit({ operation, panel_id: panel.id, expected });
        }
        return (
          <li key={panel.id}>
            <details>
              <summary>
                <span className="shot-number">
                  {String(i + 1).padStart(2, "0")}
                </span>
                <div>
                  <small>
                    {draft.shot} · {draft.expression}
                  </small>
                  <p>{draft.action}</p>
                  <em>
                    {[draft.dialogue, draft.reply]
                      .filter(Boolean)
                      .join(" / ") || "无对白"}
                  </em>
                </div>
                <span className="shot-state">
                  {drafts[panel.id]
                    ? "未保存"
                    : panel.current_version_id
                      ? "已出图"
                      : "编辑"}
                </span>
              </summary>
              <PanelEditor
                panel={panel}
                draft={draft}
                dirty={!!drafts[panel.id]}
                disabled={busy}
                saving={savingId === panel.id}
                onChange={(content) => change(panel.id, content)}
                onSave={(content) => save(panel, content)}
              />
            </details>
            <div className="shot-actions">
              <button
                disabled={locked || i === 0}
                onClick={() => send("earlier")}
              >
                ↑ 前移
              </button>
              <button
                disabled={locked || i === panels.length - 1}
                onClick={() => send("later")}
              >
                ↓ 后移
              </button>
              <button
                disabled={locked || panels.length >= 16}
                onClick={() => send("insert")}
              >
                ＋ 在后面加一镜
              </button>
              <button
                disabled={locked || panels.length <= 2}
                onClick={() => send("remove")}
              >
                移除
              </button>
            </div>
          </li>
        );
      })}
    </ol>
  );
}
