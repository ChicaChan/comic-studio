import { useQuery } from "@tanstack/react-query";
import { keys } from "../lib/queries";
import { api } from "../lib/api";
import type { ComposeOptions, Panel } from "../lib/types";
import { AssetImage } from "./ui";

const positions = { tl: "左上", tr: "右上", bl: "左下", br: "右下" };
const layouts = {
  mobile: "手机 3:4",
  "2x2": "经典四格",
  focus: "放大末格",
  strip: "纵向条漫",
};

function Thumbnail({ panel, projectId }: { panel: Panel; projectId: number }) {
  const versions = useQuery({
    queryKey: keys.versions(projectId, panel.id),
    queryFn: ({ signal }) => api.versions.list(projectId, panel.id, signal),
  });
  const asset = versions.data?.find(
    (v) => v.id === panel.current_version_id,
  )?.asset_id;
  return asset ? (
    <AssetImage
      key={asset}
      assetId={asset}
      alt={"第" + (panel.index + 1) + "格底图"}
    />
  ) : null;
}

export function CompositionEditor({
  panels,
  projectId,
  title,
  value,
  change,
  disabled,
}: {
  panels: Panel[];
  title: string;
  projectId: number;
  value: ComposeOptions;
  change: (value: ComposeOptions) => void;
  disabled: boolean;
}) {
  const recommended =
    panels.length !== 4 ? "strip" : title.length <= 16 ? "mobile" : "2x2";
  return (
    <fieldset className="composition" disabled={disabled}>
      <div className="pick-tools">
        <b>画幅</b>
        {(Object.keys(layouts) as (keyof typeof layouts)[])
          .filter((layout) => panels.length === 4 || layout === "strip")
          .map((layout) => (
            <button
              key={layout}
              aria-pressed={layout === value.layout}
              onClick={() => change({ ...value, layout })}
            >
              {layouts[layout]}
              {layout === recommended ? " · 推荐" : ""}
            </button>
          ))}
      </div>
      <div className="position-grid">
        {panels.map((panel, i) => {
          const corner =
            value.bubbles[i] === "auto" ? panel.suggestion : value.bubbles[i];
          const spoken = !!(panel.dialogue.trim() || panel.reply.trim());
          const pair = !!(panel.dialogue.trim() && panel.reply.trim());
          const start = corner.endsWith("l") ? "tl" : "tr";
          return (
            <label key={panel.id}>
              <div className="position-preview">
                <Thumbnail projectId={projectId} panel={panel} />
                {spoken && (
                  <span className={pair ? start : corner}>
                    {panel.dialogue.trim() || panel.reply}
                  </span>
                )}
                {pair && (
                  <span className={start === "tl" ? "br" : "bl"}>
                    {panel.reply}
                  </span>
                )}
              </div>
              <div>
                <b>{String(i + 1).padStart(2, "0")}</b>
                {spoken ? (
                  <select
                    aria-label={"第 " + (i + 1) + " 格气泡"}
                    value={
                      pair && value.bubbles[i] !== "auto"
                        ? start
                        : value.bubbles[i]
                    }
                    onChange={(e) => {
                      const bubbles = [...value.bubbles];
                      bubbles[i] = e.target.value as (typeof bubbles)[number];
                      change({ ...value, bubbles });
                    }}
                  >
                    <option value="auto">
                      自动 · {positions[panel.suggestion]}
                    </option>
                    {Object.entries(positions)
                      .filter(([key]) => !pair || key.startsWith("t"))
                      .map(([key, label]) => (
                        <option key={key} value={key}>
                          {label}
                        </option>
                      ))}
                  </select>
                ) : (
                  <span>无对白</span>
                )}
              </div>
            </label>
          );
        })}
      </div>
      <small>
        按镜头描述建议位置，接话放在对角下方。实际裁切和换行以合成图为准。
      </small>
    </fieldset>
  );
}
