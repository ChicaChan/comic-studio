import type { ComposeOptions, Panel } from "./types";

export type StudioStep = "idea" | "storyboard" | "images" | "export";

interface ProjectFormat {
  readonly id: string;
  readonly label: string;
  readonly panelCount: number;
  readonly steps: readonly { id: StudioStep; title: string }[];
  readonly defaultComposeOptions: Readonly<ComposeOptions>;
}

export const DEFAULT_PROJECT_FORMAT = {
  id: "four_panel",
  label: "四格漫画",
  panelCount: 4,
  steps: [
    { id: "idea", title: "灵感" },
    { id: "storyboard", title: "分镜" },
    { id: "images", title: "出图" },
    { id: "export", title: "导出" },
  ],
  defaultComposeOptions: {
    overflow: "error",
    vertical: false,
    layout: "2x2",
    bubbles: ["auto", "auto", "auto", "auto"],
  },
} as const satisfies ProjectFormat;

export const EVENT_STORY = {
  ...DEFAULT_PROJECT_FORMAT,
  id: "event_story",
  label: "事件故事",
  panelCount: 0,
  steps: [
    { id: "idea", title: "原事件" },
    ...DEFAULT_PROJECT_FORMAT.steps.slice(1),
  ],
} as const satisfies ProjectFormat;

export const PROJECT_FORMATS = {
  event_story: EVENT_STORY,
  [DEFAULT_PROJECT_FORMAT.id]: DEFAULT_PROJECT_FORMAT,
} as const;

export type ProjectFormatId = keyof typeof PROJECT_FORMATS;

// Only legacy records may omit the format. Never reinterpret a newer format.
export function getProjectFormat(id: string = DEFAULT_PROJECT_FORMAT.id) {
  if (!Object.prototype.hasOwnProperty.call(PROJECT_FORMATS, id)) {
    throw new Error(`当前版本不支持此项目格式：${id}`);
  }
  return PROJECT_FORMATS[id as ProjectFormatId];
}

export function getStoryboardProgress(
  panels: readonly Panel[],
  format: ProjectFormat = DEFAULT_PROJECT_FORMAT,
) {
  const expected =
    format.id === "event_story" ? panels.length : format.panelCount;
  const complete =
    expected >= 2 &&
    expected <= 16 &&
    panels.length === expected &&
    new Set(panels.map(({ index }) => index)).size === expected &&
    panels.every(
      ({ index }) => Number.isInteger(index) && index >= 0 && index < expected,
    );
  const readyPanels =
    complete &&
    panels.every(
      ({ scene, action, expression, shot }) =>
        scene.trim() && action.trim() && expression.trim() && shot.trim(),
    );
  const renderedCount = panels.filter(
    (panel) => panel.current_version_id !== null,
  ).length;
  const hasBeats = panels.some((panel) => panel.scene.trim());
  const imagesReady = complete && renderedCount === expected;
  const suggestedStep: StudioStep = imagesReady
    ? "export"
    : readyPanels
      ? "images"
      : hasBeats
        ? "storyboard"
        : "idea";
  return { readyPanels, renderedCount, hasBeats, imagesReady, suggestedStep };
}
