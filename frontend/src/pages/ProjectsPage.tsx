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
import { ProjectForm } from "../components/ProjectForm";

export function ProjectsPage() {
  const [creating, setCreating] = useState(false);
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
    onSuccess: (project) => {
      void client.invalidateQueries({ queryKey: keys.projects });
      navigate(`/p/${project.id}`);
    },
  });
  const remove = useMutation({
    mutationFn: api.projects.delete,
    onSuccess: () => {
      setDeleting(null);
      void client.invalidateQueries({ queryKey: keys.projects });
    },
  });
  return (
    <main className="page-container">
      <div className="page-title">
        <div>
          <span className="eyebrow">创作书架</span>
          <h1>
            我的漫画项目<span className="title-dot">.</span>
          </h1>
          <p>每一个故事，都从一个灵感开始。</p>
        </div>
        <Button
          onClick={() => {
            create.reset();
            setCreating(true);
          }}
        >
          ＋ 新建项目
        </Button>
      </div>
      <div className="shelf-line">
        <span>所有项目</span>
        <span>
          {projects.data ? `${projects.data.length} 个故事` : "加载中…"}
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
        <EmptyState title="你的第一篇四格漫画，从这里开始">
          <p>新建一个项目，选好题材和画风，让工坊陪你把灵感变成画面。</p>
          <Button className="mt-5" onClick={() => setCreating(true)}>
            ＋ 创建第一个项目
          </Button>
        </EmptyState>
      ) : (
        <div className="project-grid">
          {projects.data?.map((project, index) => (
            <article className="project-card" key={project.id}>
              <a
                href={`/p/${project.id}`}
                onClick={(event) => {
                  event.preventDefault();
                  navigate(`/p/${project.id}`);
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
                <span className="genre-tag">{project.genre}</span>
                <h2 className="mt-3">
                  <a
                    href={`/p/${project.id}`}
                    onClick={(e) => {
                      e.preventDefault();
                      navigate(`/p/${project.id}`);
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
      {creating && (
        <Modal
          title="开启一个新故事"
          onClose={() => {
            if (!create.isPending) setCreating(false);
          }}
        >
          <ProjectForm
            onSubmit={(data) => create.mutate(data)}
            busy={create.isPending}
            error={create.error}
            submitLabel="创建项目，进入工坊"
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
