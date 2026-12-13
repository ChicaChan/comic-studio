import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../lib/api";
import { navigate } from "../lib/navigation";
import { formatDate, keys } from "../lib/queries";
import {
  Button,
  EmptyState,
  Modal,
  QueryError,
  Skeleton,
} from "../components/ui";
import { EventPicker } from "../components/EventPicker";
import { PitchPicker } from "../components/PitchPicker";
import {
  SampleComicDialog,
  sampleComic,
  sampleComicDescription,
} from "../components/SampleComic";
import { StudioModeNote } from "../components/StudioModeNote";
import { getProjectFormat } from "../lib/projectFormats";

export function ProjectsPage() {
  const [pickingEvent, setPickingEvent] = useState(false);
  const [creating, setCreating] = useState(false);
  const [showSample, setShowSample] = useState(false);
  const [deleting, setDeleting] = useState<{
    id: number;
    title: string;
  } | null>(null);
  const client = useQueryClient();
  const projects = useQuery({
    queryKey: keys.projects,
    queryFn: ({ signal }) => api.projects.list(signal),
  });
  const create = useMutation({
    mutationFn: api.projects.create,
    onSuccess: (project, input) => {
      void client.invalidateQueries({ queryKey: keys.projects });
      navigate("/p/" + project.id + (input.pitch ? "?review" : ""));
    },
  });
  const remove = useMutation({
    mutationFn: api.projects.delete,
    onSuccess: () => {
      setDeleting(null);
      void client.invalidateQueries({ queryKey: keys.projects });
    },
  });
  function startProject() {
    create.reset();
    setShowSample(false);
    setCreating(true);
  }

  return (
    <main className="page-container">
      <section className="studio-hero" aria-labelledby="studio-hero-title">
        <div className="studio-hero-copy">
          <span className="studio-hero-kicker">漫画工坊 · 创作台</span>
          <h1 id="studio-hero-title">
            把一件真事，
            <br />
            做成一篇漫画。
          </h1>
          <p>
            从有出处的故事开始，按情节增减镜头。也可以从灵感出发，画一篇经典四格。
          </p>
          <div className="studio-hero-actions">
            <Button onClick={() => setPickingEvent(true)}>
              从真实事件开始
            </Button>
            <Button variant="secondary" onClick={startProject}>
              开始创作四格
            </Button>
            <Button variant="secondary" onClick={() => setShowSample(true)}>
              先看成品示例
            </Button>
          </div>
        </div>
        <figure className="studio-hero-art">
          <img
            src={sampleComic}
            width={1100}
            height={825}
            alt={sampleComicDescription}
          />
          <figcaption>项目真实样张 · 保存前可以逐格改图或改字</figcaption>
        </figure>
      </section>
      <StudioModeNote />
      <div className="studio-library-header">
        <h2>作品书架</h2>
        <span>
          {projects.data ? `${projects.data.length} 个项目` : "正在读取项目"}
        </span>
      </div>
      <QueryError error={projects.error} />
      {projects.isError && (
        <Button variant="secondary" onClick={() => void projects.refetch()}>
          重新加载项目
        </Button>
      )}
      {projects.isPending ? (
        <Skeleton count={3} />
      ) : projects.data?.length === 0 ? (
        <EmptyState title="你的第一篇漫画，从这里开始">
          <p>选一篇真实报道，或者从三篇原创四格里挑一个开场。</p>
        </EmptyState>
      ) : (
        <div className="project-grid">
          {projects.data?.map((project, index) => (
            <article className="project-card" key={project.id}>
              <a
                href={`/p/${project.id}`}
                onClick={(event) => {
                  event.preventDefault();
                  navigate("/p/" + project.id);
                }}
                className="project-cover"
                aria-label={`打开项目：${project.title}`}
              >
                <div className="mini-panels" aria-hidden="true">
                  <span>✦</span>
                  <span>…</span>
                  <span>↗</span>
                  <span>◎</span>
                </div>
                <span className="cover-number">
                  故事 {String(index + 1).padStart(2, "0")}
                </span>
              </a>
              <div className="p-5">
                <span className="genre-tag">
                  {getProjectFormat(project.format).label} · {project.genre}
                </span>
                <h2 className="mt-3">
                  <a
                    href={`/p/${project.id}`}
                    onClick={(e) => {
                      e.preventDefault();
                      navigate("/p/" + project.id);
                    }}
                  >
                    {project.title}
                  </a>
                </h2>
                <p className="muted text-sm mt-2 break-words">
                  画风：{project.style}
                </p>
                <p className="muted text-xs mt-4">
                  创建时间：{formatDate(project.created_at)}
                </p>
                <div className="flex justify-between items-center mt-5 border-t border-stone-200 pt-4">
                  <Button
                    variant="ghost"
                    onClick={() => navigate(`/p/${project.id}`)}
                  >
                    继续创作 ↗
                  </Button>
                  <Button
                    variant="ghost"
                    className="text-red-700"
                    onClick={() => {
                      remove.reset();
                      setDeleting(project);
                    }}
                  >
                    删除
                  </Button>
                </div>
              </div>
            </article>
          ))}
        </div>
      )}
      {pickingEvent && <EventPicker onClose={() => setPickingEvent(false)} />}
      {showSample && (
        <SampleComicDialog
          onClose={() => setShowSample(false)}
          onCreate={startProject}
        />
      )}
      {creating && (
        <Modal
          title={`新建${getProjectFormat().label}`}
          onClose={() => {
            if (!create.isPending) setCreating(false);
          }}
        >
          <PitchPicker
            onSubmit={(data) => create.mutate(data)}
            busy={create.isPending}
            error={create.error}
          />
        </Modal>
      )}
      {deleting && (
        <Modal
          title="删除这个项目？"
          onClose={() => {
            if (!remove.isPending) setDeleting(null);
          }}
        >
          <p className="muted mb-5">
            将删除「{deleting.title}」及其创作内容，此操作无法撤销。
          </p>
          <QueryError error={remove.error} />
          <div className="flex justify-end gap-3 mt-5">
            <Button
              variant="secondary"
              disabled={remove.isPending}
              onClick={() => setDeleting(null)}
            >
              取消
            </Button>
            <Button
              variant="danger"
              busy={remove.isPending}
              onClick={() => remove.mutate(deleting.id)}
            >
              确认删除
            </Button>
          </div>
        </Modal>
      )}
    </main>
  );
}
