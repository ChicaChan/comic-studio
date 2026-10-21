import type { Panel, PanelContent } from "../lib/types";
import { Button } from "./ui";

const fields: { key: keyof PanelContent; label: string }[] = [
  { key: "scene", label: "场景" },
  { key: "action", label: "动作" },
  { key: "expression", label: "表情" },
  { key: "shot", label: "镜头" },
  { key: "dialogue", label: "台词" },
];

export function PanelEditor({
  panel,
  draft,
  onChange,
  onSave,
  saving,
  disabled,
  dirty,
}: {
  panel: Panel;
  draft: PanelContent;
  onChange: (content: PanelContent) => void;
  onSave: (content: PanelContent) => void;
  saving: boolean;
  disabled: boolean;
  dirty: boolean;
}) {
  // 使用 Unicode 码点计数，与后端 Python 的字符长度保持一致。
  const count = Array.from(draft.dialogue).length;
  return (
    <article className="panel-editor">
      <div className="panel-head">
        <span className="panel-number">
          {String(panel.index + 1).padStart(2, "0")}
        </span>
        <strong>第 {panel.index + 1} 格</strong>
        {dirty && <span className="muted text-xs ml-auto">未保存</span>}
      </div>
      {fields.map(({ key, label }) => (
        <label
          className={`field panel-field ${key === "dialogue" && count >= 50 ? "near-limit" : ""} ${key === "dialogue" && count > 60 ? "over-limit" : ""}`}
          key={key}
        >
          <span>
            {label}
            {key === "dialogue" && (
              <span className="char-count" aria-live="polite">
                {count}/60 字
              </span>
            )}
          </span>
          <textarea
            rows={key === "shot" ? 1 : 2}
            value={draft[key]}
            readOnly={key !== "dialogue"}
            disabled={disabled}
            aria-label={`第 ${panel.index + 1} 格${label}`}
            placeholder={
              key === "dialogue" ? "输入这一格的台词" : "生成分镜后显示"
            }
            onChange={(event) =>
              onChange({
                scene: draft.scene,
                action: draft.action,
                expression: draft.expression,
                shot: draft.shot,
                dialogue: draft.dialogue,
                [key]: event.target.value,
              })
            }
          />
        </label>
      ))}
      {count > 60 && (
        <p className="field-note text-red-700">
          已超过 60 字，合成时可能发生台词溢出。
        </p>
      )}
      <Button
        variant="secondary"
        onClick={() => onSave(draft)}
        busy={saving}
        disabled={disabled || !dirty}
      >
        保存本格台词
      </Button>
      <p className="field-note">
        当前接口仅允许保存台词，场景、动作、表情和镜头由分镜生成。
      </p>
    </article>
  );
}
