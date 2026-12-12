import { useState } from "react";
import type { FormEvent } from "react";
import type { ProjectInput } from "../lib/types";
import { Button, Field, QueryError } from "./ui";

export function ProjectForm({
  initial,
  onSubmit,
  busy,
  error,
  submitLabel = "保存项目信息",
}: {
  initial?: ProjectInput;
  onSubmit: (data: ProjectInput) => void;
  busy: boolean;
  error: unknown;
  submitLabel?: string;
}) {
  // 显式提取可写字段，避免把响应中的只读字段发给严格校验的接口。
  const [form, setForm] = useState<ProjectInput & { idea: string }>({
    title: initial?.title ?? "",
    idea: initial?.idea ?? "",
    genre: initial?.genre ?? "",
    style: initial?.style ?? "",
    language: initial?.language ?? "zh-CN",
  });
  function submit(event: FormEvent) {
    event.preventDefault();
    onSubmit(form);
  }
  function field(key: "title" | "genre" | "style" | "language") {
    return {
      value: form[key],
      onChange: (event: React.ChangeEvent<HTMLInputElement>) =>
        setForm({ ...form, [key]: event.target.value }),
    };
  }
  return (
    <form onSubmit={submit} className="space-y-5">
      <div className="grid gap-4 sm:grid-cols-2">
        <Field
          label="项目标题"
          required
          maxLength={255}
          placeholder="给你的故事起个名字"
          {...field("title")}
        />
        <Field
          label="题材"
          required
          maxLength={100}
          placeholder="例如：奇幻日常、校园喜剧"
          {...field("genre")}
        />
        <Field
          label="画风"
          required
          maxLength={255}
          placeholder="例如：温暖的水彩手绘"
          {...field("style")}
        />
        <Field
          label="语言"
          required
          maxLength={32}
          placeholder="例如：zh-CN"
          {...field("language")}
        />
      </div>
      <label className="field">
        <span>原始灵感</span>
        <textarea
          rows={3}
          maxLength={500}
          value={form.idea}
          onChange={(event) => setForm({ ...form, idea: event.target.value })}
          placeholder="下次生成灵感或分镜时，会用到这段描述。"
        />
      </label>
      <QueryError error={error} />
      <Button type="submit" busy={busy}>
        {submitLabel}
      </Button>
    </form>
  );
}
