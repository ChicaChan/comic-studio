import { useState } from "react";
import type { ComponentProps } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { api } from "../lib/api";
import type { Pitch } from "../lib/types";
import { QuickStartForm } from "./QuickStartForm";
import { Button, QueryError, Skeleton } from "./ui";

const first = { tone: "脑洞", material: "", batch: 0, avoid: [] as string[] };

export function PitchPicker(props: ComponentProps<typeof QuickStartForm>) {
  const [manual, setManual] = useState(false);
  const [material, setMaterial] = useState("");
  const [applied, setApplied] = useState(first);
  const capabilities = useQuery({
    queryKey: ["studio-capabilities"],
    queryFn: () => api.capabilities(),
    staleTime: 60_000,
  });
  const demo = capabilities.data?.text === "demo";
  // Cache only the empty opening request. Focus and reconnect must not spend a call.
  const initial = useQuery({
    queryKey: ["studio-pitches"],
    queryFn: () => api.pitches(first),
    staleTime: Infinity,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
  });
  const refresh = useMutation({
    mutationFn: api.pitches,
    onSuccess: (_, request) => setApplied(request),
  });
  const cards = refresh.data?.pitches ?? initial.data?.pitches ?? [];
  const waiting = initial.isFetching || refresh.isPending;
  const blocked = waiting || props.busy;
  function request(tone: string) {
    refresh.mutate({
      tone,
      material: demo ? "" : material.trim(),
      batch: tone === applied.tone ? applied.batch + 1 : 0,
      avoid: cards.map((c) => c.title),
    });
  }
  function choose(pitch: Pitch) {
    props.onSubmit({
      pitch,
      title: pitch.title,
      genre: pitch.mechanism,
      style: pitch.style,
      language: "zh-CN",
      idea: applied.material || pitch.opening + pitch.conflict + pitch.payoff,
    });
  }

  return (
    <section className="picker">
      <div className="pick-bar">
        <div className="pick-tabs">
          <button
            disabled={props.busy}
            aria-pressed={!manual}
            onClick={() => setManual(false)}
          >
            {demo ? "挑个故事" : "AI 给灵感"}
          </button>
          <button
            disabled={props.busy}
            aria-pressed={manual}
            onClick={() => setManual(true)}
          >
            自己写
          </button>
        </div>
        {!manual && (
          <div className="pick-tools">
            <span>抽象程度</span>
            {["日常", "脑洞"].map((tone) => (
              <button
                key={tone}
                disabled={blocked}
                aria-pressed={applied.tone === tone}
                onClick={() => {
                  if (tone !== applied.tone) request(tone);
                }}
              >
                {tone}
              </button>
            ))}
            <Button
              variant="secondary"
              disabled={blocked}
              onClick={() => request(applied.tone)}
            >
              ↻ 换一批
            </Button>
          </div>
        )}
      </div>
      <div hidden={!manual}>
        <QuickStartForm {...props} />
      </div>
      {!manual && (
        <>
          <p className="picker-note">
            {demo
              ? "演示脚本 · 每档两批循环。《最后一条》配有固定插画，其他故事使用占位图。"
              : "选中后就能改角色和四格分镜。每批使用一次文字生成，不会自动出图。"}
          </p>
          {!demo && (
            <details className="pick-material">
              <summary>带个自己的梗或素材 · 选填</summary>
              <textarea
                aria-label="自带素材"
                maxLength={500}
                value={material}
                placeholder="比如，猫总在视频会议时替我发言……"
                onChange={(e) => setMaterial(e.target.value)}
              />
              <Button
                disabled={blocked || !material.trim()}
                onClick={() => request(applied.tone)}
              >
                按素材出题
              </Button>
            </details>
          )}
          <QueryError
            error={refresh.error ?? (!refresh.data && initial.error)}
          />
          <QueryError error={props.error} />
          {waiting ? (
            <Skeleton count={3} />
          ) : (
            <div className="pitch-grid">
              {cards.map((card, i) => (
                <article className="pitch" key={card.title}>
                  <header>
                    <span>0{i + 1}</span>
                    <b>{card.mechanism}</b>
                  </header>
                  <h3>{card.title}</h3>
                  <dl>
                    {(["opening", "conflict", "payoff"] as const).map(
                      (key, j) => (
                        <div key={key}>
                          <dt>{["开场", "冲突", "包袱"][j]}</dt>
                          <dd>{card[key]}</dd>
                        </div>
                      ),
                    )}
                  </dl>
                  <Button disabled={blocked} onClick={() => choose(card)}>
                    用这篇开画 →
                  </Button>
                </article>
              ))}
            </div>
          )}
        </>
      )}
    </section>
  );
}
