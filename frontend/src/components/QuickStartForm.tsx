import { useId, useRef, useState } from "react";
import type { FormEvent } from "react";
import type { ProjectInput } from "../lib/types";
import { Button, Field, QueryError } from "./ui";

const presets = [
  ["水彩绘本", "柔和暖色，纸张肌理"],
  ["黑白漫画", "利落墨线，高对比网点"],
  ["复古波普", "鲜明撞色，粗轮廓"],
];
const sample =
  "雨夜，一只橘猫把最后一把伞借给了送餐员。第二天门口多了十把小伞，每把下面都坐着一只等它开店的猫。";

export function QuickStartForm({
  onSubmit,
  busy,
  error,
}: {
  onSubmit: (data: ProjectInput) => void;
  busy: boolean;
  error: unknown;
}) {
  const id = useId();
  const editor = useRef<HTMLTextAreaElement>(null);
  const [idea, setIdea] = useState("");
  const [title, setTitle] = useState("");
  const [genre, setGenre] = useState("");
  const [style, setStyle] = useState(presets[0][0]);
  const story = idea.trim();
  const autoTitle = Array.from(story.split(/[，。！？；\n]/u)[0] || story)
    .slice(0, 20)
    .join("")
    .trim();

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!story || busy) return;
    const project = {
      title: title.trim() || autoTitle,
      genre: genre.trim() || "短篇故事",
      style,
      language: "zh-CN",
      idea: story,
    };
    onSubmit(project);
  }

  return (
    <form className="quick-start space-y-5" onSubmit={submit}>
      <div className="field">
        <div className="flex items-center justify-between">
          <label htmlFor={id}>故事灵感</label>
          <Button
            variant="ghost"
            disabled={busy || !!story}
            onClick={() => {
              setIdea(sample);
              editor.current?.focus();
            }}
          >
            填入示例
          </Button>
        </div>
        <textarea
          className="quick-start-idea"
          ref={editor}
          id={id}
          required
          rows={4}
          maxLength={500}
          disabled={busy}
          placeholder="谁遇到了什么事？结尾有什么意外？"
          value={idea}
          onChange={(event) => setIdea(event.target.value)}
          aria-describedby={id + "-count"}
        />
        <small id={id + "-count"}>{idea.length} / 500</small>
      </div>
      <fieldset disabled={busy}>
        <legend className="mb-2">选择画风</legend>
        <div className="quick-start-presets grid gap-3 sm:grid-cols-3">
          {presets.map(([name, hint]) => (
            <label
              key={name}
              className="quick-start-preset flex cursor-pointer items-center gap-2"
              data-selected={style === name}
            >
              <input
                type="radio"
                name={id + "-style"}
                value={name}
                checked={style === name}
                onChange={() => setStyle(name)}
              />
              <span>
                <strong className="block">{name}</strong>
                <small>{hint}</small>
              </span>
            </label>
          ))}
        </div>
      </fieldset>
      <details className="quick-start-settings">
        <summary>标题和题材 · 选填</summary>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field
            label="标题（选填）"
            placeholder={autoTitle || "默认取故事开头"}
            maxLength={255}
            disabled={busy}
            value={title}
            onChange={(event) => setTitle(event.target.value)}
          />
          <Field
            label="题材（选填）"
            placeholder="短篇故事"
            maxLength={100}
            disabled={busy}
            value={genre}
            onChange={(event) => setGenre(event.target.value)}
          />
        </div>
      </details>
      <QueryError error={error} />
      <div className="quick-start-actions flex flex-wrap items-center justify-between gap-3">
        <small className="field-note">
          创建项目不需要 API 密钥，也不会自动生成图片。
        </small>
        <Button type="submit" busy={busy} disabled={!story}>
          创建项目
        </Button>
      </div>
    </form>
  );
}
