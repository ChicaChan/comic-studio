import { useRef, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "../lib/api";
import { keys } from "../lib/queries";
import type { Character, CharacterInput } from "../lib/types";
import { AssetImage, Button, Field, QueryError } from "./ui";

export function CharacterCard({
  character,
  projectId,
}: {
  character: Character;
  projectId: number;
}) {
  const client = useQueryClient();
  const input = useRef<HTMLInputElement>(null);
  const [editing, setEditing] = useState(false);
  const [form, setForm] = useState<CharacterInput>({
    name: character.name,
    appearance_anchor: character.appearance_anchor,
  });
  const [saved, setSaved] = useState("");
  const refresh = () =>
    client.invalidateQueries({ queryKey: keys.characters(projectId) });
  const update = useMutation({
    mutationFn: (body: CharacterInput) =>
      api.characters.update(projectId, character.id, body),
    onSuccess: async () => {
      setEditing(false);
      setSaved("角色已保存。");
      await refresh();
    },
  });
  const remove = useMutation({
    mutationFn: () => api.characters.delete(projectId, character.id),
    onSuccess: refresh,
  });
  const upload = useMutation({
    mutationFn: (file: File) =>
      api.characters.upload(projectId, character.id, file),
    onSuccess: async () => {
      setSaved("参考图待审核。请点开核对后批准。");
      await refresh();
    },
  });
  const review = useMutation({
    mutationFn: () => api.characters.review(projectId, character),
    onSuccess: async () => {
      setSaved("");
      await refresh();
    },
  });
  const busy =
    review.isPending ||
    update.isPending ||
    remove.isPending ||
    upload.isPending;

  return (
    <article className="character-card">
      <div className="character-row">
        <div className="avatar" aria-hidden="true">
          {Array.from(character.name)[0]}
        </div>
        <div className="character-copy">
          <h3>{character.name}</h3>
          <p>{character.appearance_anchor}</p>
          {character.reference_asset_id !== null && (
            <strong className="text-sm">
              {character.approved ? "已批准 · 全篇主参考" : "未批准"}
            </strong>
          )}
        </div>
        {character.reference_asset_id !== null ? (
          <AssetImage
            key={character.reference_asset_id}
            assetId={character.reference_asset_id}
            alt={`${character.name} 参考图`}
            className="reference-thumb"
            onOpen
          />
        ) : (
          <div className="reference-empty">尚无参考图</div>
        )}
        <div className="character-actions">
          <input
            ref={input}
            className="sr-only"
            type="file"
            accept="image/png,image/jpeg"
            disabled={busy}
            aria-label={`为角色${character.name}选择参考图`}
            onChange={(event) => {
              const file = event.target.files?.[0];
              if (file) {
                setSaved("");
                upload.mutate(file);
              }
              event.target.value = "";
            }}
          />
          {character.reference_asset_id !== null && (
            <Button
              disabled={busy}
              onClick={() => review.mutate()}
              busy={review.isPending}
            >
              {character.approved ? "撤销批准" : "批准为主参考"}
            </Button>
          )}
          <Button
            variant="secondary"
            busy={upload.isPending}
            disabled={busy}
            onClick={() => input.current?.click()}
          >
            上传参考图
          </Button>
          <Button
            variant="ghost"
            disabled={busy}
            onClick={() => {
              setForm({
                name: character.name,
                appearance_anchor: character.appearance_anchor,
              });
              setEditing((value) => !value);
            }}
          >
            编辑
          </Button>
          <Button
            variant="ghost"
            busy={remove.isPending}
            disabled={busy}
            onClick={() => {
              if (
                window.confirm(
                  `确定删除角色「${character.name}」？此操作无法撤销。`,
                )
              )
                remove.mutate();
            }}
          >
            删除
          </Button>
        </div>
      </div>
      <div className="px-4">
        <QueryError error={review.error} />
        <QueryError error={upload.error} />
        <QueryError error={remove.error} />
        {saved && (
          <p className="field-note pb-3" role="status">
            {saved}
          </p>
        )}
      </div>
      {editing && (
        <form
          className="character-edit"
          onSubmit={(event) => {
            event.preventDefault();
            update.mutate(form);
          }}
        >
          <Field
            label="角色名字"
            required
            maxLength={100}
            value={form.name}
            onChange={(event) => setForm({ ...form, name: event.target.value })}
          />
          <label className="field">
            <span>外貌锚点</span>
            <textarea
              required
              rows={3}
              aria-label="外貌锚点"
              value={form.appearance_anchor}
              onChange={(event) =>
                setForm({ ...form, appearance_anchor: event.target.value })
              }
            />
          </label>
          <QueryError error={update.error} />
          <div className="flex gap-3">
            <Button type="submit" busy={update.isPending} disabled={busy}>
              保存角色
            </Button>
            <Button
              variant="ghost"
              onClick={() => setEditing(false)}
              disabled={busy}
            >
              取消
            </Button>
          </div>
        </form>
      )}
    </article>
  );
}
