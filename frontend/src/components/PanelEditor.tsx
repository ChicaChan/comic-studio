import type { Panel, PanelContent } from "../lib/types";
import { Button } from "./ui";

const fieldLimits = {
  scene: 2000,
  action: 2000,
  expression: 2000,
  shot: 100,
  dialogue: 2000,
  reply: 60,
};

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
  const invalid =
    fields.some(
      ({ key }) =>
        (key !== "dialogue" && !draft[key].trim()) ||
        Array.from(draft[key].trim()).length > fieldLimits[key],
    ) || count > fieldLimits.dialogue;
  const visualDirty = fields.some(
    ({ key }) => key !== "dialogue" && draft[key].trim() !== panel[key],
  );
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
            disabled={disabled}
            aria-label={`第 ${panel.index + 1} 格${label}`}
            placeholder={
              key === "dialogue"
                ? "输入这一格的台词（可留空）"
                : `填写这一格的${label}`
            }
            onChange={(event) =>
              onChange({
                scene: draft.scene,
                action: draft.action,
                expression: draft.expression,
                shot: draft.shot,
                dialogue: draft.dialogue,
                reply: draft.reply,
                [key]: event.target.value,
              })
            }
          />
        </label>
      ))}
      <label className="field panel-field">
        <span>接话 · 选填</span>
        <input
          value={draft.reply}
          maxLength={60}
          disabled={disabled}
          aria-label={"第 " + (panel.index + 1) + " 格接话"}
          placeholder="另一位角色说……"
          onChange={(e) => onChange({ ...draft, reply: e.target.value })}
        />
      </label>
      {count > 60 && (
        <p className="field-note text-red-700">
          已超过 60 字，合成时可能发生台词溢出。
        </p>
      )}
      <Button
        variant="secondary"
        onClick={() => onSave(draft)}
        busy={saving}
        disabled={disabled || !dirty || invalid}
      >
        保存这一格
      </Button>
      {dirty && invalid && (
        <p className="field-note text-red-700">
          场景、动作、表情和镜头不能留空。镜头限 100 字，其它字段限 2,000 字。
        </p>
      )}
      {visualDirty && panel.current_version_id !== null && (
        <p className="field-note">
          画面描述改动后，这格需要重新出图。原图保留在版本历史。
        </p>
      )}
    </article>
  );
}
