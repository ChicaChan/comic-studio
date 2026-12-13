import { useState } from "react";
import type { FormEvent } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "../lib/api";
import type { EventInput, RealEvent } from "../lib/types";
import { keys } from "../lib/queries";
import { navigate } from "../lib/navigation";
import { Button, Field, Modal, QueryError, Skeleton } from "./ui";

export function SourceDetails({ event }: { event: RealEvent }) {
  return (
    <div className="source-details">
      <p className="source-credit">
        <a target="_blank" rel="noopener noreferrer" href={event.source_url}>
          {event.source_name} ↗
        </a>
        <time>{event.published_at}</time>
      </p>
      <h3>{event.title}</h3>
      <h4>报道经过</h4>
      <ol>
        {event.facts.map((fact, i) => (
          <li key={i}>{fact}</li>
        ))}
      </ol>
      {event.unknowns.length > 0 && (
        <div className="source-boundary">
          <h4>未经证实 · 改编时保留分寸</h4>
          {event.unknowns.map((line, i) => (
            <p key={i}>{line}</p>
          ))}
        </div>
      )}
      <h4>漫画切入点 · 非原报道</h4>
      <p>{event.adaptation_hook}</p>
    </div>
  );
}

function ManualEvent({
  submit,
  busy,
}: {
  submit: (event: EventInput) => void;
  busy: boolean;
}) {
  const [error, setError] = useState("");
  function save(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    const field = (key: string) => String(data.get(key) ?? "").trim();
    const lines = (key: string) =>
      field(key)
        .split("\n")
        .map((s) => s.trim())
        .filter(Boolean);
    const facts = lines("facts");
    const unknowns = lines("unknowns");
    if (
      facts.length < 2 ||
      facts.length > 16 ||
      unknowns.length > 10 ||
      [...facts, ...unknowns].some((line) => line.length > 255)
    ) {
      setError("经过写 2–16 行，存疑处最多 10 行，每行不超过 255 字。");
      return;
    }
    setError("");
    submit({
      title: field("title"),
      source_name: field("source_name"),
      source_url: field("source_url"),
      published_at: field("published_at"),
      facts,
      unknowns,
      summary: facts.join(" ").slice(0, 500),
      cast: field("cast") || undefined,
      props: field("props") || undefined,
    });
  }
  return (
    <form onSubmit={save} className="event-import">
      <p>
        只为你创建一个项目，不会抓取链接或发布到公共事件库。请先核实报道，隐去素人姓名和联系方式。
      </p>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="事件标题" name="title" required maxLength={255} />
        <Field
          label="原报道网址"
          name="source_url"
          type="url"
          pattern="https://.+"
          placeholder="https://…"
          required
          maxLength={2048}
        />
        <Field label="来源媒体" name="source_name" required maxLength={255} />
        <Field label="报道日期" name="published_at" type="date" required />
      </div>
      <label className="field">
        <span>报道经过 · 一行一件事，至少两行</span>
        <textarea
          rows={4}
          required
          name="facts"
          placeholder={"先发生了什么？\n后来如何？"}
        />
      </label>
      <label className="field">
        <span>尚未证实的细节 · 选填，每行一条</span>
        <textarea rows={2} name="unknowns" />
      </label>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="虚构角色外形 · 选填" name="cast" maxLength={255} />
        <Field label="固定道具 · 选填" name="props" maxLength={255} />
      </div>
      {error && <p role="alert">{error}</p>}
      <Button type="submit" busy={busy}>
        导入并拆分镜头 →
      </Button>
    </form>
  );
}

export function EventPicker({ onClose }: { onClose: () => void }) {
  const client = useQueryClient();
  const [manual, setManual] = useState(false);
  const [selected, setSelected] = useState<string>();
  const events = useQuery({
    queryKey: ["events"],
    queryFn: ({ signal }) => api.events.list(signal),
  });
  const mode = useQuery({
    queryKey: ["studio-capabilities"],
    queryFn: () => api.capabilities(),
    staleTime: 60000,
  });
  const create = useMutation({
    mutationFn: (input: string | EventInput) =>
      typeof input === "string"
        ? api.events.adapt(input)
        : api.events.import(input),
    onSuccess: (project) => {
      void client.invalidateQueries({ queryKey: keys.projects });
      client.setQueryData(keys.project(project.id), project);
      navigate("/p/" + project.id + "?review");
    },
  });
  const chosen =
    events.data?.find((item) => item.id === selected) ?? events.data?.[0];
  return (
    <Modal
      title="从真实事件开始"
      onClose={() => {
        if (!create.isPending) onClose();
      }}
    >
      <div className="event-picker">
        <div className="pick-tools">
          <button
            aria-pressed={!manual}
            disabled={create.isPending}
            onClick={() => {
              create.reset();
              setManual(false);
            }}
          >
            精选报道
          </button>
          <button
            aria-pressed={manual}
            disabled={create.isPending}
            onClick={() => {
              create.reset();
              setManual(true);
            }}
          >
            ＋ 导入自己的报道
          </button>
        </div>
        <p className="field-note">
          {mode.data?.text === "demo"
            ? "人工整理，非实时热榜。演示模式使用预编分镜，导入时按事实逐行拆镜，不调用模型。"
            : "人工整理，非实时热榜。创建时会将事件内容交给已配置的文本服务编排，暂不出图。"}
        </p>
        {manual ? (
          <ManualEvent
            submit={(input) => create.mutate(input)}
            busy={create.isPending}
          />
        ) : (
          <>
            <QueryError error={events.error} />
            {events.isPending && <Skeleton count={3} />}
            {chosen && (
              <div className="event-grid">
                <nav aria-label="事件选题">
                  {events.data?.map((event, index) => (
                    <button
                      key={event.id}
                      aria-pressed={event.id === chosen.id}
                      disabled={create.isPending}
                      onClick={() => {
                        setSelected(event.id);
                        create.reset();
                      }}
                    >
                      <span>{String(index + 1).padStart(2, "0")}</span>
                      <strong>{event.title}</strong>
                    </button>
                  ))}
                </nav>
                <article>
                  <SourceDetails event={chosen} />
                  <Button
                    busy={create.isPending}
                    onClick={() => create.mutate(chosen.id)}
                  >
                    用这件事拆分镜 →
                  </Button>
                </article>
              </div>
            )}
          </>
        )}
        <QueryError error={create.error} />
        <div className="event-more">
          去找报道：
          <a
            href="https://www.yzwb.net/news/sh/"
            target="_blank"
            rel="noreferrer"
          >
            紫牛社会 ↗
          </a>
          <a
            href="https://www.ctdsb.net/video.html"
            target="_blank"
            rel="noreferrer"
          >
            极目视频 ↗
          </a>
          <a
            href="https://www.weibo.com/1818hjy?tabtype=newVideo"
            target="_blank"
            rel="noreferrer"
          >
            1818 黄金眼 ↗
          </a>
        </div>
      </div>
    </Modal>
  );
}
