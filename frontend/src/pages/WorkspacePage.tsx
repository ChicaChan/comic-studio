import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../lib/api";
import { navigate } from "../lib/navigation";
import { keys } from "../lib/queries";
import type {
  ComposeOptions,
  InspirationCandidate,
  PanelContent,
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
import { ProjectForm } from "../components/ProjectForm";
import { CharacterCard } from "../components/CharacterCard";
import { GenerationCard } from "../components/GenerationCard";
import { PanelEditor } from "../components/PanelEditor";
import { DownloadButton } from "../components/DownloadButton";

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
  const [newCharacter, setNewCharacter] = useState({
    name: "",
    appearance_anchor: "",
  });
  const [drafts, setDrafts] = useState<Record<number, PanelContent>>({});
  const [composeAsset, setComposeAsset] = useState<number | null>(null);
  const [composeOptions, setComposeOptions] = useState<ComposeOptions>({
    overflow: "error",
    vertical: false,
  });
  const [notice, setNotice] = useState("");
  const previousJobs = useRef(new Map<number, string>());

  useEffect(() => {
    if (!jobs.data) return;
    // 对比上次观察到的状态，完成时同步版本、当前图片和实际用量。
    const changed = jobs.data.some(
      (job) =>
        previousJobs.current.get(job.id) !== `${job.status}:${job.attempts}`,
    );
    const justSucceeded = jobs.data.some(
      (job) =>
        job.status === "succeeded" &&
        previousJobs.current.has(job.id) &&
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
    if (justSucceeded) setComposeAsset(null);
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
      api.inspiration.apply(projectId, candidates[index]),
    onSuccess: async (value, index) => {
      client.setQueryData(keys.storyboard(projectId), value);
      setDrafts({});
      setChosenCandidate(index);
      setComposeAsset(null);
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
      setComposeAsset(null);
      setNotice("四格分镜已生成，请检查后保存需要修改的台词。");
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
    mutationFn: ({ id, content }: { id: number; content: PanelContent }) =>
      api.storyboard.update(projectId, id, { dialogue: content.dialogue }),
    onSuccess: async (_saved, variables) => {
      setDrafts((current) => {
        const next = { ...current };
        delete next[variables.id];
        return next;
      });
      setComposeAsset(null);
      setNotice("本格台词已保存。");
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
          ? `已提交 ${value.length} 格生成任务。已有成功画面的格子由后端保留，需要更换画面时可单独重绘。`
          : "四格均已有成功版本。需要更换画面时，请点击对应格的重绘按钮。",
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
  const compose = useMutation({
    mutationFn: () => api.compose(projectId, composeOptions),
    onSuccess: (asset) => {
      setComposeAsset(asset.id);
      setNotice("整页已合成，可以预览并下载 PNG。");
    },
  });
  const panelList = storyboard.data?.panels ?? [];
  const activeJobs =
    jobs.data?.some(
      (job) => job.status === "queued" || job.status === "running",
    ) ?? false;
  const hasDrafts = Object.keys(drafts).length > 0;
  const creativeBusy =
    apply.isPending || makeStoryboard.isPending || savePanel.isPending;
  const readyPanels =
    panelList.length === 4 &&
    panelList.every(
      (panel) => panel.scene && panel.action && panel.expression && panel.shot,
    );

  function confirmOverwrite() {
    return window.confirm(
      hasDrafts
        ? "重新生成或应用灵感会替换当前分镜及未保存的修改，确定继续？"
        : "这会替换现有分镜内容，已有画面仍保留在版本历史中。确定继续？",
    );
  }
  function changePanel(panelId: number, content: PanelContent) {
    setDrafts((current) => ({ ...current, [panelId]: content }));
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
          <button className="back-link" onClick={() => navigate("/")}>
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
            <span className="eyebrow">故事工作台 · 项目 {projectId}</span>
            <h1>{project.data.title}</h1>
            <p>灵感 → 分镜 → 生成 → 合成 → 下载，一页完成。</p>
          </div>
        </div>
        <QueryError error={usage.error} />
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
        <Section
          step="A"
          title="项目信息"
          description="故事的名字、题材与视觉方向。"
        >
          <ProjectForm
            key={JSON.stringify(project.data)}
            initial={project.data}
            onSubmit={(data) => updateProject.mutate(data)}
            busy={updateProject.isPending || creativeBusy}
            error={updateProject.error}
          />
        </Section>
        <Section
          step="B"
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
          <QueryError error={inspiration.error} />
          <QueryError error={apply.error} />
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
                    <span>{chosenCandidate === index ? "已采用 ✓" : "✦"}</span>
                  </div>
                  <h3>{candidate.title}</h3>
                  <p className="candidate-logline">{candidate.logline}</p>
                  <p className="muted text-sm mt-4">画风描述</p>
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
                      if (
                        (!panelList.some((panel) => panel.scene) &&
                          !hasDrafts) ||
                        confirmOverwrite()
                      )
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
        <Section
          step="C"
          title="角色"
          description="固定角色名字和外貌锚点，可上传 PNG 或 JPEG 参考图，上限 10MB。"
        >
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
        </Section>
        <Section
          step="D"
          title="分镜（4 格）"
          description="逐格检查场景、动作、表情、镜头和台词，台词建议不超过 60 字。"
          action={
            <Button
              onClick={() => {
                if (
                  (!panelList.some((panel) => panel.scene) && !hasDrafts) ||
                  confirmOverwrite()
                )
                  makeStoryboard.mutate();
              }}
              busy={makeStoryboard.isPending}
              disabled={creativeBusy || activeJobs || updateProject.isPending}
            >
              生成分镜
            </Button>
          }
        >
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
            <Skeleton count={4} />
          ) : (
            panelList.length > 0 && (
              <div className="storyboard-grid">
                {panelList.map((panel) => (
                  <PanelEditor
                    key={panel.id}
                    panel={panel}
                    draft={drafts[panel.id] ?? panel}
                    onChange={(content) => changePanel(panel.id, content)}
                    onSave={(content) =>
                      savePanel.mutate({ id: panel.id, content })
                    }
                    saving={
                      savePanel.isPending &&
                      savePanel.variables?.id === panel.id
                    }
                    disabled={creativeBusy || activeJobs}
                    dirty={Boolean(drafts[panel.id])}
                  />
                ))}
              </div>
            )
          )}
        </Section>
        <Section
          step="E"
          title="生成画面"
          description="每 3 秒更新任务，全部结束后自动停止；失败格可单独重试。"
          action={
            <Button
              onClick={() => generateAll.mutate()}
              busy={generateAll.isPending}
              disabled={
                !readyPanels ||
                hasDrafts ||
                activeJobs ||
                generateOne.isPending ||
                creativeBusy ||
                jobs.isPending ||
                jobs.isError
              }
            >
              生成全部 4 格
            </Button>
          }
        >
          {!readyPanels && (
            <p className="field-note mb-4">先生成完整分镜，再开始绘制画面。</p>
          )}
          {hasDrafts && (
            <p className="field-note mb-4">
              有尚未保存的分镜修改，请先保存后生成或合成。
            </p>
          )}
          <QueryError error={jobs.error} />
          <QueryError error={generateAll.error} />
          <QueryError error={generateOne.error} />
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
                const job = jobs.data
                  ?.filter((item) => item.panel_id === panel.id)
                  .at(-1);
                return (
                  <GenerationCard
                    key={panel.id}
                    panel={panel}
                    job={job}
                    projectId={projectId}
                    onGenerate={() =>
                      generateOne.mutate({
                        panelId: panel.id,
                        redraw: panel.current_version_id !== null,
                      })
                    }
                    busy={
                      generateOne.isPending &&
                      generateOne.variables?.panelId === panel.id
                    }
                    disabled={
                      !readyPanels ||
                      hasDrafts ||
                      creativeBusy ||
                      generateAll.isPending ||
                      generateOne.isPending ||
                      jobs.isError
                    }
                    onRestore={() => setComposeAsset(null)}
                  />
                );
              })}
            </div>
          )}
        </Section>
        <Section
          step="F"
          title="合成与导出"
          description="使用当前选中的四格版本排版，并将台词合成为 PNG。"
        >
          <div className="compose-controls">
            <label className="field">
              <span>台词溢出处理</span>
              <select
                value={composeOptions.overflow}
                onChange={(event) =>
                  setComposeOptions({
                    ...composeOptions,
                    overflow: event.target.value as ComposeOptions["overflow"],
                  })
                }
              >
                <option value="error">保留台词并报告溢出</option>
                <option value="truncate">截断溢出台词</option>
              </select>
            </label>
            <label className="check-field">
              <input
                type="checkbox"
                checked={composeOptions.vertical}
                onChange={(event) =>
                  setComposeOptions({
                    ...composeOptions,
                    vertical: event.target.checked,
                  })
                }
              />
              <span>竖向排列</span>
            </label>
            <Button
              onClick={() => compose.mutate()}
              busy={compose.isPending}
              disabled={
                !panelList.every(
                  (panel) => panel.current_version_id !== null,
                ) ||
                panelList.length !== 4 ||
                hasDrafts ||
                activeJobs ||
                creativeBusy
              }
            >
              合成整页
            </Button>
          </div>
          <QueryError error={compose.error} />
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
          ) : (
            <p className="field-note mt-5">
              四格画面成功后，点击「合成整页」生成预览。台词溢出时会显示具体原因。
            </p>
          )}
        </Section>
        <Section
          step="G"
          title="版本历史"
          description="查看每格历次成功画面，随时切回之前的版本。"
        >
          <div className="version-grid">
            {panelList.map((panel) => (
              <GenerationCard
                key={panel.id}
                panel={panel}
                projectId={projectId}
                historyOnly
                disabled={activeJobs || hasDrafts || compose.isPending}
                onRestore={() => setComposeAsset(null)}
              />
            ))}
          </div>
        </Section>
      </div>
    </main>
  );
}
