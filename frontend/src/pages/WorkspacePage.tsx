import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../lib/api";
import { navigate } from "../lib/navigation";
import { keys } from "../lib/queries";
import type {
  ComposeOptions,
  InspirationCandidate,
  Job,
  Panel,
  PanelContent,
  SequenceEdit,
} from "../lib/types";
import {
  AssetImage,
  Button,
  EmptyState,
  Field,
  QueryError,
  Section,
  Skeleton,
} from "../components/ui";
import { SourceDetails } from "../components/EventPicker";
import { ShotSequence } from "../components/ShotSequence";
import { CompositionEditor } from "../components/CompositionEditor";
import { ProjectForm } from "../components/ProjectForm";
import { ReferenceSample } from "../components/ReferenceSample";
import { CharacterCard } from "../components/CharacterCard";
import { GenerationCard } from "../components/GenerationCard";
import { PanelEditor } from "../components/PanelEditor";
import {
  comicFilename,
  DownloadButton,
  saveFile,
} from "../components/DownloadButton";
import { StudioSteps } from "../components/StudioSteps";
import { StudioModeNote } from "../components/StudioModeNote";
import {
  getProjectFormat,
  getStoryboardProgress,
  type StudioStep,
} from "../lib/projectFormats";

function charactersReference(mode?: string) {
  switch (mode) {
    case "mock":
      return "演示模式只模拟参考请求，不会按照片生成画面。";
    case "edit":
      return "已批准的主参考将发送给图片服务，用于后续出图和重绘。请逐格核对外形。";
    case "off":
      return "当前图片服务未启用参考编辑，仅使用文字描述，不发送参考图。";
    default:
      return "参考能力尚未确认。";
  }
}
const panelFields = [
  "scene",
  "action",
  "expression",
  "shot",
  "dialogue",
  "reply",
] as const;

function changedPanelFields(
  panel: Panel,
  draft: PanelContent,
): Partial<PanelContent> {
  const changes: Partial<PanelContent> = {};
  for (const field of panelFields) {
    const value = field === "dialogue" ? draft[field] : draft[field].trim();
    if (value !== panel[field]) changes[field] = value;
  }
  return changes;
}

function makeKey() {
  return (
    globalThis.crypto?.randomUUID?.() ??
    `${Date.now()}-${Math.random().toString(36).slice(2)}`
  );
}

export function WorkspacePage({ projectId }: { projectId: number }) {
  const client = useQueryClient();
  const project = useQuery({
    queryKey: keys.project(projectId),
    queryFn: ({ signal }) => api.projects.get(projectId, signal),
  });
  const format = getProjectFormat(project.data?.format);
  const event = project.data?.source_event;
  const capabilities = useQuery({
    queryKey: ["studio-capabilities"],
    queryFn: () => api.capabilities(),
    staleTime: 60_000,
  });
  const reference = charactersReference(capabilities.data?.reference);
  const usage = useQuery({
    queryKey: keys.usage,
    queryFn: ({ signal }) => api.usage(signal),
  });
  const characters = useQuery({
    queryKey: keys.characters(projectId),
    queryFn: ({ signal }) => api.characters.list(projectId, signal),
  });
  const storyboard = useQuery({
    queryKey: keys.storyboard(projectId),
    queryFn: ({ signal }) => api.storyboard.get(projectId, signal),
  });
  const jobs = useQuery({
    queryKey: keys.jobs(projectId),
    queryFn: ({ signal }) => api.generation.jobs(projectId, signal),
    refetchInterval: (query) =>
      query.state.data?.some(
        (job) => job.status === "queued" || job.status === "running",
      )
        ? 3000
        : false,
  });
  const [candidates, setCandidates] = useState<InspirationCandidate[]>([]);
  const [chosenCandidate, setChosenCandidate] = useState<number | null>(null);
  const [adoptCandidateStyle, setAdoptCandidateStyle] = useState(false);
  const [newCharacter, setNewCharacter] = useState({
    name: "",
    appearance_anchor: "",
  });
  const [drafts, setDrafts] = useState<Record<number, PanelContent>>({});
  const [selectedOptions, setComposeOptions] = useState<ComposeOptions | null>(
    null,
  );
  const [notice, setNotice] = useState("");
  const [selectedStep, setSelectedStep] = useState<StudioStep | null>(() =>
    new URLSearchParams(window.location.search).has("review")
      ? "storyboard"
      : null,
  );
  useEffect(() => {
    if (new URLSearchParams(window.location.search).has("review"))
      window.history.replaceState(null, "", window.location.pathname);
  }, []);
  const stageHeading = useRef<HTMLHeadingElement>(null);
  const shouldFocusStage = useRef(false);
  const previousJobs = useRef(new Map<number, string>());

  useEffect(() => {
    if (!jobs.data) return;
    // 对比上次观察到的状态，完成时同步版本、当前图片和实际用量。
    const changed = jobs.data.some(
      (job) =>
        previousJobs.current.get(job.id) !== `${job.status}:${job.attempts}`,
    );
    previousJobs.current = new Map(
      jobs.data.map((job) => [job.id, `${job.status}:${job.attempts}`]),
    );
    if (changed) {
      void client.invalidateQueries({ queryKey: keys.storyboard(projectId) });
      void client.invalidateQueries({ queryKey: keys.versions(projectId) });
      void client.invalidateQueries({ queryKey: keys.usage });
    }
  }, [jobs.data, client, projectId]);

  const updateProject = useMutation({
    mutationFn: (value: Parameters<typeof api.projects.update>[1]) =>
      api.projects.update(projectId, value),
    onSuccess: async (value) => {
      client.setQueryData(keys.project(projectId), value);
      setNotice("项目信息已保存。");
      await client.invalidateQueries({ queryKey: keys.projects });
    },
  });
  const inspiration = useMutation({
    mutationFn: () => api.inspiration.generate(projectId),
    onSuccess: (value) => {
      setCandidates(value.candidates);
      setChosenCandidate(null);
    },
  });
  const apply = useMutation({
    mutationFn: (index: number) =>
      api.inspiration.apply(projectId, {
        ...candidates[index],
        style_prompt: adoptCandidateStyle
          ? candidates[index].style_prompt
          : (project.data?.style ?? candidates[index].style_prompt),
      }),
    onSuccess: async (value, index) => {
      client.setQueryData(keys.storyboard(projectId), value);
      setDrafts({});
      setChosenCandidate(index);
      openStep("storyboard");
      setNotice(
        "灵感已应用到项目标题、画风和四格节拍。接下来可以添加角色并生成完整分镜。",
      );
      await Promise.all([
        client.invalidateQueries({ queryKey: keys.project(projectId) }),
        client.invalidateQueries({ queryKey: keys.projects }),
      ]);
    },
  });
  const makeStoryboard = useMutation({
    mutationFn: () => api.storyboard.generate(projectId),
    onSuccess: (value) => {
      client.setQueryData(keys.storyboard(projectId), value);
      setDrafts({});
      setNotice("分镜已生成。检查场景和台词，满意再开始出图。");
    },
  });
  const addCharacter = useMutation({
    mutationFn: (value: typeof newCharacter) =>
      api.characters.create(projectId, value),
    onSuccess: async () => {
      setNewCharacter({ name: "", appearance_anchor: "" });
      await client.invalidateQueries({ queryKey: keys.characters(projectId) });
    },
  });
  const savePanel = useMutation({
    mutationFn: ({ panel, content }: { panel: Panel; content: PanelContent }) =>
      api.storyboard.update(
        projectId,
        panel.id,
        changedPanelFields(panel, content),
      ),
    onSuccess: async (saved, variables) => {
      client.setQueryData(
        keys.storyboard(projectId),
        (current: typeof storyboard.data) =>
          current
            ? {
                panels: current.panels.map((panel) =>
                  panel.id === saved.id ? saved : panel,
                ),
              }
            : current,
      );
      setDrafts((current) => {
        const next = { ...current };
        delete next[variables.panel.id];
        return next;
      });
      setNotice(
        saved.current_version_id === null &&
          variables.panel.current_version_id !== null
          ? "分镜已保存。这格需要重新出图，旧图保留在版本历史。"
          : "这格分镜已保存。只修改台词不会重绘底图。",
      );
      await client.invalidateQueries({ queryKey: keys.storyboard(projectId) });
    },
  });
  async function refreshJobs() {
    await Promise.all([
      client.invalidateQueries({ queryKey: keys.jobs(projectId) }),
      client.invalidateQueries({ queryKey: keys.usage }),
    ]);
  }
  const generateAll = useMutation({
    mutationFn: () => api.generation.all(projectId, makeKey()),
    onSuccess: async (value) => {
      setNotice(
        value.length
          ? `已提交 ${value.length} 格生成任务，已有画面的格子不会重画。`
          : "全部镜头已有画面，可以去合成导出，或单独重绘。",
      );
      await refreshJobs();
    },
  });
  const generateOne = useMutation({
    mutationFn: ({ panelId, redraw }: { panelId: number; redraw: boolean }) =>
      api.generation.panel(projectId, panelId, makeKey(), redraw),
    onSuccess: async () => {
      setNotice("单格任务已提交，完成后会自动更新预览。");
      await refreshJobs();
    },
  });
  const panelList = storyboard.data?.panels ?? [];
  const count = event ? panelList.length : format.panelCount;
  const sequence = useMutation({
    mutationFn: (input: SequenceEdit) =>
      api.storyboard.sequence(projectId, input),
    onMutate: () =>
      client.cancelQueries({ queryKey: keys.storyboard(projectId) }),
    onSuccess: (value, input) => {
      const previous = new Map(
        panelList.map((panel, i) => [panel.id, composeOptions.bubbles[i]]),
      );
      setComposeOptions({
        ...composeOptions,
        layout: value.panels.length === 4 ? composeOptions.layout : "strip",
        bubbles: value.panels.map((panel) => previous.get(panel.id) ?? "auto"),
      });
      client.setQueryData(keys.storyboard(projectId), value);
      setNotice(
        input.operation === "insert"
          ? "已插入一镜反应。点开新镜头可修改动作和对白。"
          : "顺序已保存，其他镜头的画面随镜头一起保留。",
      );
    },
    onError: () =>
      void client.invalidateQueries({ queryKey: keys.storyboard(projectId) }),
  });
  const approved =
    characters.data?.find((c) => c.approved)?.reference_asset_id ?? null;
  const isDemo = capabilities.data?.images === "demo";
  const needsReference = Boolean(
    event &&
    !isDemo &&
    (capabilities.data?.reference !== "edit" || approved === null),
  );
  const useReference = useMutation({
    mutationFn: (panelId: number) =>
      api.generation.useReference(projectId, panelId),
    onSuccess: async () => {
      await Promise.all([
        client.invalidateQueries({ queryKey: keys.storyboard(projectId) }),
        client.invalidateQueries({ queryKey: keys.versions(projectId) }),
      ]);
      setNotice("主参考已作为这格的原画，没有调用模型。");
    },
  });
  const latestSample = jobs.data
    ?.filter((job) => job.kind === "reference-sample")
    .at(-1);
  const createSample = useMutation({
    mutationFn: (input: { panelId: number; replaceJobId?: number }) =>
      api.generation.referenceSample(
        projectId,
        input.panelId,
        makeKey(),
        input.replaceJobId,
      ),
    onSuccess: async () => {
      approveSample.reset();
      await refreshJobs();
    },
  });
  const approveSample = useMutation({
    mutationFn: (jobId: number) =>
      api.generation.approveReferenceSample(projectId, jobId),
    onSuccess: async () => {
      await Promise.all([
        client.invalidateQueries({ queryKey: keys.characters(projectId) }),
        client.invalidateQueries({ queryKey: keys.storyboard(projectId) }),
        client.invalidateQueries({ queryKey: keys.versions(projectId) }),
      ]);
      setNotice("已批准样片，并直接用作对应镜头。剩余镜头会沿用这张主参考。");
    },
  });
  const activeJobs =
    jobs.data?.some(
      (job) => job.status === "queued" || job.status === "running",
    ) ?? false;
  const hasDrafts = Object.keys(drafts).length > 0;
  const creativeBusy =
    apply.isPending ||
    makeStoryboard.isPending ||
    savePanel.isPending ||
    sequence.isPending;
  const imageBusy =
    activeJobs ||
    generateAll.isPending ||
    generateOne.isPending ||
    useReference.isPending ||
    createSample.isPending ||
    approveSample.isPending;
  const { readyPanels, renderedCount, hasBeats, imagesReady, suggestedStep } =
    getStoryboardProgress(panelList, format);
  const stage = selectedStep ?? suggestedStep;
  const renderKey = [
    "latest-render",
    projectId,
    project.data?.title,
    panelList.map(({ current_version_id, dialogue, reply }) => [
      reply,
      current_version_id,
      dialogue,
    ]),
  ] as const;
  const savedRender = useQuery({
    queryKey: renderKey,
    queryFn: ({ signal }) => api.latestRender(projectId, signal),
    enabled: imagesReady && !imageBusy && stage === "export",
  });
  const saved = savedRender.data;
  const composeOptions: ComposeOptions = (selectedOptions?.bubbles.length ===
  count
    ? selectedOptions
    : null) ??
    saved ?? {
      ...format.defaultComposeOptions,
      bubbles: Array.from({ length: count }, () => "auto" as const),
      layout: event
        ? "strip"
        : (project.data?.title.length ?? 0) <= 16
          ? ("mobile" as const)
          : ("2x2" as const),
    };
  const composeAsset =
    saved &&
    !imageBusy &&
    !hasDrafts &&
    saved.overflow === composeOptions.overflow &&
    saved.layout === composeOptions.layout &&
    saved.bubbles.every((bubble, i) => bubble === composeOptions.bubbles[i]) &&
    saved.vertical === composeOptions.vertical
      ? saved.asset_id
      : null;
  const compose = useMutation({
    mutationFn: () => api.compose(projectId, composeOptions),
    onMutate: () => client.cancelQueries({ queryKey: renderKey, exact: true }),
    onSuccess: (asset) => {
      client.setQueryData(renderKey, { ...composeOptions, asset_id: asset.id });
      setNotice("整页已合成，可以预览并下载 PNG。");
    },
  });
  const slides = useMutation({
    mutationFn: () => api.composeSlides(projectId, composeOptions),
    onSuccess: (blob) => {
      saveFile(blob, comicFilename(project.data?.title ?? "", "-多图.zip"));
      setNotice(`已导出 ${count} 张带对白的 PNG。解压后按编号上传即可。`);
    },
  });
  const exportBusy = compose.isPending || slides.isPending;
  const settingsBusy = creativeBusy || imageBusy || exportBusy;
  const cannotExport =
    !imagesReady ||
    hasDrafts ||
    imageBusy ||
    creativeBusy ||
    savedRender.isFetching;
  const hasDetailedStoryboard = panelList.some(
    ({ action, expression, shot, dialogue }) =>
      Boolean(action || expression || shot || dialogue),
  );
  const latestJobByPanel = new Map<number, Job>();
  for (const job of jobs.data ?? [])
    if (job.kind !== "reference-sample")
      latestJobByPanel.set(job.panel_id, job);
  const stages = {
    idea: event
      ? "核对报道与改编"
      : hasBeats
        ? "已有故事方向"
        : "从一个点子开始",
    storyboard: readyPanels ? `${count} 格可审阅` : "完善起承转合",
    images: `${renderedCount} / ${count} 格就绪`,
    export: composeAsset !== null ? "PNG 可下载" : "排版并预览",
  };

  useEffect(() => {
    if (!shouldFocusStage.current) return;
    shouldFocusStage.current = false;
    stageHeading.current?.focus();
    stageHeading.current?.scrollIntoView({ block: "nearest" });
  }, [stage]);

  useEffect(() => {
    if (!hasDrafts) return;
    function warn(event: BeforeUnloadEvent) {
      event.preventDefault();
      event.returnValue = "";
    }
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [hasDrafts]);

  function openStep(step: StudioStep) {
    setNotice("");
    if (stage !== step) shouldFocusStage.current = true;
    setSelectedStep(step);
  }
  function leaveWorkspace() {
    if (hasDrafts && !window.confirm("有未保存的分镜，确定返回项目列表？"))
      return;
    navigate("/");
  }

  function confirmOverwrite() {
    return window.confirm(
      hasDrafts
        ? "重新生成或应用灵感会替换当前分镜及未保存的修改，确定继续？"
        : "这会替换现有分镜内容，已有画面仍保留在版本历史中。确定继续？",
    );
  }
  function changePanel(panelId: number, content: PanelContent) {
    const saved = panelList.find((panel) => panel.id === panelId);
    setDrafts((current) => {
      if (saved && !Object.keys(changedPanelFields(saved, content)).length) {
        const next = { ...current };
        delete next[panelId];
        return next;
      }
      return { ...current, [panelId]: content };
    });
  }

  if (project.isPending)
    return (
      <main className="page-container">
        <Skeleton count={5} />
      </main>
    );
  if (project.isError || !project.data)
    return (
      <main className="page-container">
        <Button variant="ghost" onClick={() => navigate("/")}>
          ← 项目列表
        </Button>
        <QueryError error={project.error} />
        <Button onClick={() => void project.refetch()}>重新加载</Button>
      </main>
    );

  return (
    <main className="workspace">
      <div className="workspace-top">
        <div className="workspace-top-inner">
          <button className="back-link" onClick={leaveWorkspace}>
            ← 项目列表
          </button>
          <div className="usage-strip" aria-label="当前用量">
            <span>
              调用次数 <b>{usage.data?.calls ?? "—"}</b>
            </span>
            <span>
              失败次数 <b>{usage.data?.failures ?? "—"}</b>
            </span>
            <span>
              估算费用{" "}
              <b>
                {usage.data?.cost === "unknown"
                  ? "价格未知"
                  : (usage.data?.cost ?? "—")}
              </b>
            </span>
            {usage.isFetching && <span>更新中…</span>}
          </div>
        </div>
      </div>
      <div className="workspace-main">
        <div className="workspace-title">
          <div>
            <span className="eyebrow">{format.label} · 创作台</span>
            <h1>{project.data.title}</h1>
            <p>
              {project.data.genre} · {project.data.style}
            </p>
          </div>
        </div>
        <StudioModeNote />
        <StudioSteps
          steps={format.steps}
          current={stage}
          details={stages}
          onSelect={openStep}
        />
        <h2 className="studio-stage-heading" tabIndex={-1} ref={stageHeading}>
          {
            {
              idea: event ? "原报道与改编依据" : "从一个故事开始",
              storyboard: "审阅分镜",
              images: "把分镜画出来",
              export: "预览并导出",
            }[stage]
          }
        </h2>
        <QueryError error={usage.error} />
        {stage !== "storyboard" && hasDrafts && (
          <div className="studio-draft-note" role="status">
            有 {Object.keys(drafts).length} 格未保存，保存后才能出图或导出。
            <Button variant="ghost" onClick={() => openStep("storyboard")}>
              回到分镜
            </Button>
          </div>
        )}
        {notice && (
          <div className="success-note" role="status">
            {notice}
            <button
              className="ml-3 underline"
              aria-label="关闭操作提示"
              onClick={() => setNotice("")}
            >
              关闭
            </button>
          </div>
        )}
        <div
          id="studio-idea"
          className="studio-stage"
          hidden={stage !== "idea"}
        >
          <details className="studio-secondary">
            <summary>项目设置 · 标题、题材、画风</summary>
            <ProjectForm
              key={JSON.stringify(project.data)}
              initial={project.data}
              onSubmit={(data) => updateProject.mutate(data)}
              busy={updateProject.isPending || settingsBusy}
              error={updateProject.error}
            />
          </details>
          {event ? (
            <section className="work-section">
              <SourceDetails event={event} />
            </section>
          ) : (
            <Section
              step="01"
              title="灵感"
              description="生成三个故事方向，挑一个继续。"
              action={
                <Button
                  onClick={() => inspiration.mutate()}
                  busy={inspiration.isPending}
                  disabled={creativeBusy || updateProject.isPending}
                >
                  ✦ 生成灵感
                </Button>
              }
            >
              {project.data.idea && (
                <div className="studio-origin-idea">
                  <strong>你的原始灵感</strong>
                  <p>{project.data.idea}</p>
                </div>
              )}
              <QueryError error={inspiration.error} />
              <QueryError error={apply.error} />
              {candidates.length > 0 && (
                <label className="check-field mb-4">
                  <input
                    type="checkbox"
                    checked={adoptCandidateStyle}
                    disabled={settingsBusy}
                    onChange={(event) =>
                      setAdoptCandidateStyle(event.target.checked)
                    }
                  />
                  <span>选故事时也采用它建议的画风（默认保留当前画风）</span>
                </label>
              )}
              {inspiration.isPending ? (
                <Skeleton count={3} />
              ) : candidates.length ? (
                <div className="candidate-grid">
                  {candidates.map((candidate, index) => (
                    <article
                      className="candidate-card"
                      key={`${candidate.title}-${index}`}
                    >
                      <div className="candidate-top">
                        <span>候选 {String(index + 1).padStart(2, "0")}</span>
                        <span>
                          {chosenCandidate === index ? "已采用 ✓" : "✦"}
                        </span>
                      </div>
                      <h3>{candidate.title}</h3>
                      <p className="candidate-logline">{candidate.logline}</p>
                      <p className="muted text-sm mt-4">建议画风</p>
                      <p>{candidate.style_prompt}</p>
                      <h4>四拍故事</h4>
                      <ol>
                        {candidate.beats.map((beat, beatIndex) => (
                          <li key={beatIndex}>
                            <span>{beatIndex + 1}</span>
                            {beat}
                          </li>
                        ))}
                      </ol>
                      <Button
                        className="w-full mt-5"
                        disabled={
                          creativeBusy || activeJobs || updateProject.isPending
                        }
                        busy={apply.isPending && apply.variables === index}
                        onClick={() => {
                          if ((!hasBeats && !hasDrafts) || confirmOverwrite())
                            apply.mutate(index);
                        }}
                      >
                        用这个
                      </Button>
                    </article>
                  ))}
                </div>
              ) : (
                <EmptyState title="灵感还在路上">
                  <p>点击「生成灵感」，看看哪个故事最让你心动。</p>
                </EmptyState>
              )}
            </Section>
          )}
          <div className="studio-next">
            <Button variant="secondary" onClick={() => openStep("storyboard")}>
              {hasBeats ? "继续到分镜" : "已有点子，直接编分镜"} →
            </Button>
          </div>
        </div>

        <div
          id="studio-storyboard"
          className="studio-stage"
          hidden={stage !== "storyboard"}
        >
          {event && (
            <aside className="continuity">
              <div>
                <b>全篇角色</b>
                <span>
                  {characters.data
                    ?.map((c) => c.appearance_anchor)
                    .join("；") || "请在下方设置角色"}
                </span>
              </div>
              <div>
                <b>重复道具</b>
                <span>{event.props}</span>
              </div>
              <div>
                <b>改编边界</b>
                <span>
                  {event.unknowns.join(" ") ||
                    "对白与角色均为创作演绎，请核对原报道。"}
                </span>
              </div>
            </aside>
          )}
          <details
            className="studio-secondary"
            open={event && approved === null ? true : undefined}
          >
            <summary>
              {event ? "全篇主参考" : "角色与参考图"} ·{" "}
              {characters.data?.map((c) => c.name).join("、") || "可选"}
              {characters.data?.length
                ? `（${characters.data.length} ${event ? "组" : "位"}）`
                : ""}
              {event && approved !== null ? " · 已批准" : ""}
            </summary>
            <p className="field-note">
              {event
                ? "先选好全篇的样子。可以在「出图」生成一张样片再批准，也可以上传角色设定图或无对白成图（PNG／JPEG，≤10 MB）。换图后须重新批准，旧图不混入新版。"
                : reference +
                  " 上传 PNG 或 JPEG（≤10 MB）后核对并批准。全篇共用一张主参考，批准新图将替换原选择。修改角色或换图后须重新批准。"}
            </p>
            <QueryError error={characters.error} />
            {characters.isError && (
              <Button
                variant="secondary"
                onClick={() => void characters.refetch()}
              >
                重新加载角色
              </Button>
            )}
            {characters.isPending ? (
              <Skeleton count={2} />
            ) : characters.data?.length ? (
              <div className="character-list">
                {characters.data.map((character) => (
                  <CharacterCard
                    key={character.id}
                    character={character}
                    projectId={projectId}
                    eventStory={Boolean(event)}
                    locked={event ? imageBusy : false}
                    hasImages={renderedCount > 0}
                  />
                ))}
              </div>
            ) : (
              !characters.isError && (
                <EmptyState title="故事里会出现谁？">
                  <p>添加一位主角，为分镜和画面生成建立角色锚点。</p>
                </EmptyState>
              )
            )}
            <form
              className="character-form"
              onSubmit={(event) => {
                event.preventDefault();
                addCharacter.mutate(newCharacter);
              }}
            >
              <Field
                label="角色名字"
                required
                maxLength={100}
                placeholder="例如：小满"
                value={newCharacter.name}
                onChange={(event) =>
                  setNewCharacter({ ...newCharacter, name: event.target.value })
                }
              />
              <label className="field">
                <span>外貌锚点</span>
                <textarea
                  required
                  rows={2}
                  placeholder="描述发型、服装、标志性特征……"
                  value={newCharacter.appearance_anchor}
                  onChange={(event) =>
                    setNewCharacter({
                      ...newCharacter,
                      appearance_anchor: event.target.value,
                    })
                  }
                />
              </label>
              <div className="flex items-end">
                <Button type="submit" busy={addCharacter.isPending}>
                  ＋ 添加角色
                </Button>
              </div>
            </form>
            <QueryError error={addCharacter.error} />
          </details>
          <Section
            step="02"
            title={event ? `镜头顺序 · ${count} 镜` : `分镜（${count} 格）`}
            description={
              event
                ? "点开镜头改动作和对白。每篇 2–16 镜，保存后可增减或调整顺序。改字不重绘。"
                : "改画面只重画对应格。台词可留空，叹号结尾自动强调。接话排在下方，改字不重绘。"
            }
            action={
              event && capabilities.data?.text !== "provider" ? null : (
                <Button
                  onClick={() => {
                    if (
                      (!hasDetailedStoryboard && !hasDrafts) ||
                      confirmOverwrite()
                    )
                      makeStoryboard.mutate();
                  }}
                  busy={makeStoryboard.isPending}
                  disabled={
                    creativeBusy || activeJobs || updateProject.isPending
                  }
                >
                  {event ? "AI 重编分镜" : "生成分镜"}
                </Button>
              )
            }
          >
            <QueryError error={sequence.error} />
            <QueryError error={storyboard.error} />
            <QueryError error={makeStoryboard.error} />
            <QueryError error={savePanel.error} />
            {storyboard.isError && (
              <Button
                variant="secondary"
                onClick={() => void storyboard.refetch()}
              >
                重新加载分镜
              </Button>
            )}
            {storyboard.isPending || makeStoryboard.isPending ? (
              <Skeleton count={count || 3} />
            ) : event ? (
              <ShotSequence
                panels={panelList}
                drafts={drafts}
                busy={settingsBusy}
                savingId={
                  savePanel.isPending ? savePanel.variables.panel.id : undefined
                }
                change={changePanel}
                save={(panel, content) => savePanel.mutate({ panel, content })}
                edit={(value) => sequence.mutate(value)}
              />
            ) : (
              panelList.length > 0 && (
                <div className="storyboard-grid">
                  {panelList.map((panel) => (
                    <PanelEditor
                      key={panel.id}
                      panel={panel}
                      draft={drafts[panel.id] ?? panel}
                      onChange={(content) => changePanel(panel.id, content)}
                      onSave={(content) => savePanel.mutate({ panel, content })}
                      saving={
                        savePanel.isPending &&
                        savePanel.variables?.panel.id === panel.id
                      }
                      disabled={settingsBusy}
                      dirty={Boolean(drafts[panel.id])}
                    />
                  ))}
                </div>
              )
            )}
          </Section>
          <div className="studio-next">
            <Button variant="ghost" onClick={() => openStep("idea")}>
              {event ? "← 回到原事件" : "← 回到灵感"}
            </Button>
            <Button
              disabled={!readyPanels || hasDrafts || creativeBusy}
              onClick={() => openStep("images")}
            >
              确认分镜，去出图 →
            </Button>
          </div>
        </div>

        <div
          id="studio-images"
          className="studio-stage"
          hidden={stage !== "images"}
        >
          <Section
            step="03"
            title="生成画面"
            description="只补画缺图的格子。可以单格重试、重绘或选回历史版本。"
            action={
              <Button
                onClick={() => {
                  if (
                    !event ||
                    capabilities.data?.images === "demo" ||
                    window.confirm(
                      `将提交 ${count - renderedCount} 个出图任务，可能产生费用。要继续吗？`,
                    )
                  )
                    generateAll.mutate();
                }}
                busy={generateAll.isPending}
                disabled={
                  !readyPanels ||
                  needsReference ||
                  imagesReady ||
                  hasDrafts ||
                  activeJobs ||
                  generateOne.isPending ||
                  creativeBusy ||
                  jobs.isPending ||
                  jobs.isError
                }
              >
                {event
                  ? `绘制缺图 · ${count - renderedCount} 镜`
                  : renderedCount === 0
                    ? "绘制四格"
                    : "补画缺图"}
              </Button>
            }
          >
            {event && (
              <div className="studio-draft-note mb-4">
                {needsReference
                  ? capabilities.data?.reference !== "edit"
                    ? "真实出图需要配置支持参考图编辑的图片 API，不能用纯文字代替。"
                    : "先从一个镜头生成并批准样片，或上传和批准自己的主参考。"
                  : isDemo
                    ? "演示模式只做流程验证。真实出图必须先批准主参考。"
                    : "每一镜都使用同一张主参考独立出图，不把上一镜当作参考。"}
                <Button variant="ghost" onClick={() => openStep("storyboard")}>
                  核对主参考
                </Button>
              </div>
            )}
            {event &&
              capabilities.data?.reference === "edit" &&
              approved === null && (
                <ReferenceSample
                  panels={panelList}
                  job={latestSample}
                  disabled={
                    activeJobs ||
                    creativeBusy ||
                    hasDrafts ||
                    !characters.data?.length ||
                    jobs.isPending ||
                    jobs.isError ||
                    createSample.isPending ||
                    approveSample.isPending
                  }
                  submitting={createSample.isPending}
                  approving={approveSample.isPending}
                  error={createSample.error ?? approveSample.error}
                  submit={(panelId, replaceJobId) =>
                    createSample.mutate({ panelId, replaceJobId })
                  }
                  approve={(jobId) => approveSample.mutate(jobId)}
                />
              )}
            {!event && (
              <p className="field-note mb-4">
                {characters.data?.some((c) => c.approved)
                  ? "主参考 · " +
                    characters.data.find((c) => c.approved)?.name +
                    "。" +
                    reference
                  : "暂无已批准的主参考。仅使用文字描述，可回到分镜上传参考图。"}
              </p>
            )}
            {!readyPanels && (
              <div className="studio-draft-note">
                先生成或填写完整分镜，再开始绘制画面。
                <Button variant="ghost" onClick={() => openStep("storyboard")}>
                  去分镜
                </Button>
              </div>
            )}
            {hasDrafts && (
              <p className="field-note mb-4">
                有尚未保存的分镜修改，请先保存后生成或合成。
              </p>
            )}
            <QueryError error={jobs.error} />
            <QueryError error={generateAll.error} />
            <QueryError error={generateOne.error} />
            <QueryError error={useReference.error} />
            <div className="mb-4 flex items-center gap-4">
              <Button
                variant="ghost"
                busy={jobs.isFetching}
                onClick={() => void jobs.refetch()}
              >
                刷新任务状态
              </Button>
              <span className="muted text-xs" role="status">
                {activeJobs
                  ? "有任务正在运行，自动更新中"
                  : "当前没有进行中的任务"}
              </span>
            </div>
            {jobs.isPending ? (
              <Skeleton count={2} />
            ) : (
              <div className="generation-list">
                {panelList.map((panel) => {
                  const lastJob = latestJobByPanel.get(panel.id);
                  const job =
                    lastJob?.status === "succeeded" &&
                    panel.current_version_id === null
                      ? undefined
                      : lastJob;
                  return (
                    <GenerationCard
                      key={panel.id}
                      panel={panel}
                      job={job}
                      projectId={projectId}
                      anchor={
                        event
                          ? {
                              id: approved,
                              disabled:
                                activeJobs ||
                                imageBusy ||
                                creativeBusy ||
                                hasDrafts ||
                                !readyPanels,
                              use: () => {
                                if (
                                  window.confirm(
                                    "把已批准的主参考原图用于这一镜？不会调用模型，请确认它就是这格需要的画面。",
                                  )
                                )
                                  useReference.mutate(panel.id);
                              },
                            }
                          : undefined
                      }
                      onGenerate={() => {
                        if (
                          !event ||
                          isDemo ||
                          window.confirm(
                            "用当前主参考重新绘制这一镜？这会调用图片 API。",
                          )
                        )
                          generateOne.mutate({
                            panelId: panel.id,
                            redraw:
                              panel.current_version_id !== null ||
                              lastJob?.status === "succeeded",
                          });
                      }}
                      busy={
                        generateOne.isPending &&
                        generateOne.variables?.panelId === panel.id
                      }
                      disabled={
                        !readyPanels ||
                        needsReference ||
                        hasDrafts ||
                        creativeBusy ||
                        generateAll.isPending ||
                        generateOne.isPending ||
                        compose.isPending ||
                        jobs.isError
                      }
                    />
                  );
                })}
              </div>
            )}
          </Section>
          <div className="studio-next">
            <Button variant="ghost" onClick={() => openStep("storyboard")}>
              ← 回到分镜
            </Button>
            <Button
              disabled={!imagesReady || hasDrafts || imageBusy}
              onClick={() => openStep("export")}
            >
              去合成导出 →
            </Button>
          </div>
        </div>

        <div
          id="studio-export"
          className="studio-stage"
          hidden={stage !== "export"}
        >
          <Section
            step="04"
            title="合成与导出"
            description={
              event
                ? `按当前 ${count} 镜的阅读顺序导出：可拼成长图，也可一镜一张。`
                : "保留气泡和对白，可导出一整页或四张单独的 PNG。"
            }
          >
            {imagesReady && (
              <CompositionEditor
                title={project.data.title}
                projectId={projectId}
                panels={panelList}
                value={composeOptions}
                change={setComposeOptions}
                disabled={exportBusy || savedRender.isFetching}
              />
            )}
            <div className="compose-controls">
              <label className="field">
                <span>台词溢出处理</span>
                <select
                  value={composeOptions.overflow}
                  disabled={exportBusy}
                  onChange={(event) => {
                    setComposeOptions({
                      ...composeOptions,
                      overflow: event.target
                        .value as ComposeOptions["overflow"],
                    });
                  }}
                >
                  <option value="error">保留台词并报告溢出</option>
                  <option value="truncate">截断溢出台词</option>
                </select>
              </label>
              <label className="check-field">
                <input
                  type="checkbox"
                  checked={composeOptions.vertical}
                  disabled={exportBusy}
                  onChange={(event) => {
                    setComposeOptions({
                      ...composeOptions,
                      vertical: event.target.checked,
                    });
                  }}
                />
                <span>竖排对白</span>
              </label>
              <Button
                onClick={() => compose.mutate()}
                busy={compose.isPending}
                disabled={cannotExport || slides.isPending}
              >
                {event ? "合成长图" : "合成整页"}
              </Button>
              <Button
                variant="secondary"
                onClick={() => slides.mutate()}
                busy={slides.isPending}
                disabled={cannotExport || compose.isPending}
              >
                ↓ 导出多图 ZIP
              </Button>
            </div>
            <p className="field-note mt-3">
              多图包按阅读顺序编号，每张都是独立的 1080 × 1080
              PNG，含本镜对白。解压后可按编号上传。
            </p>
            <QueryError
              error={compose.error ?? slides.error ?? savedRender.error}
            />
            {composeAsset !== null ? (
              <div className="compose-result">
                <div className="compose-preview">
                  <AssetImage
                    key={composeAsset}
                    assetId={composeAsset}
                    alt={`${project.data.title} 合成预览`}
                    onOpen
                  />
                </div>
                <div>
                  <h3>页面已合成</h3>
                  <p className="muted mt-1 text-sm">点击预览可查看完整图片。</p>
                  <DownloadButton
                    assetId={composeAsset}
                    title={project.data.title}
                  />
                </div>
              </div>
            ) : savedRender.isFetching ? (
              <Skeleton />
            ) : (
              <p className="field-note mt-5">
                画面就绪后，点击合成生成预览。台词溢出时会显示具体原因。
              </p>
            )}
          </Section>
          <div className="studio-next">
            <Button variant="ghost" onClick={() => openStep("images")}>
              ← 回到出图
            </Button>
          </div>
        </div>
      </div>
    </main>
  );
}
