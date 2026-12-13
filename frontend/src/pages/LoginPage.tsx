import { useState } from "react";
import type { FormEvent } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api, setToken } from "../lib/api";
import { navigate } from "../lib/navigation";
import { Button, Field, QueryError } from "../components/ui";
import type { Credentials } from "../lib/types";
import { SampleComicDialog } from "../components/SampleComic";

export function LoginPage() {
  const [tab, setTab] = useState<"login" | "register">("login");
  const [form, setForm] = useState<Credentials>({ email: "", password: "" });
  const [registered, setRegistered] = useState(false);
  const [showSample, setShowSample] = useState(false);
  const client = useQueryClient();
  const mutation = useMutation({
    mutationFn: async (data: Credentials) => {
      if (tab === "register") {
        await api.auth.register(data);
        return null;
      }
      return api.auth.login(data);
    },
    onSuccess: (token) => {
      if (!token) {
        setRegistered(true);
        setTab("login");
        setForm((value) => ({ ...value, password: "" }));
        return;
      }
      client.clear();
      setToken(token.access_token);
      navigate("/", true);
    },
  });
  function submit(event: FormEvent) {
    event.preventDefault();
    mutation.mutate(form);
  }
  function switchTab(next: "login" | "register") {
    setTab(next);
    mutation.reset();
    setRegistered(false);
  }
  return (
    <main className="login-shell">
      <div className="login-intro">
        <a href="/login" className="brand">
          <span className="brand-mark">漫</span>漫画工坊
        </a>
        <span className="eyebrow mt-16 block">让一个小小的念头，变成故事</span>
        <h1>
          真实的故事，
          <br />
          值得一镜一镜画。
        </h1>
        <p>
          选一件真事，或从四格灵感开始。设定角色、编排分镜、生成画面，
          <br className="hidden sm:block" />
          在这里完成属于你的第一篇漫画。
        </p>
        <Button
          variant="secondary"
          className="login-sample-link mt-5"
          onClick={() => setShowSample(true)}
        >
          不登录，先看成品示例
        </Button>
        <div className="comic-decoration" aria-hidden="true">
          <span>灵感 ✦</span>
          <span>角色 ◉</span>
          <span>故事 …</span>
          <span>开画 ↗</span>
        </div>
      </div>
      <div className="login-card">
        <div className="mb-7">
          <span className="eyebrow">创作从这里开始</span>
          <h2 className="mt-2">
            {tab === "login" ? "欢迎回来" : "创建你的账号"}
          </h2>
          <p className="muted mt-2">把想象留在纸上，把作品留在这里。</p>
        </div>
        <div role="tablist" aria-label="账号操作" className="tabs">
          <button
            role="tab"
            aria-selected={tab === "login"}
            onClick={() => switchTab("login")}
            disabled={mutation.isPending}
          >
            登录
          </button>
          <button
            role="tab"
            aria-selected={tab === "register"}
            onClick={() => switchTab("register")}
            disabled={mutation.isPending}
          >
            注册
          </button>
        </div>
        {registered && (
          <p className="success-note" role="status">
            注册成功，请使用刚才的邮箱和密码登录。
          </p>
        )}
        <form onSubmit={submit} className="space-y-5">
          <Field
            label="邮箱"
            type="email"
            autoComplete="email"
            required
            maxLength={320}
            placeholder="请输入邮箱"
            value={form.email}
            onChange={(e) => setForm({ ...form, email: e.target.value })}
          />
          <Field
            label="密码"
            type="password"
            autoComplete={tab === "login" ? "current-password" : "new-password"}
            required
            hint={
              tab === "register"
                ? "至少 8 位，最多 72 个 UTF-8 字节。"
                : undefined
            }
            placeholder={
              tab === "register" ? "设置至少 8 位的密码" : "请输入密码"
            }
            value={form.password}
            onChange={(e) => setForm({ ...form, password: e.target.value })}
          />
          <QueryError error={mutation.error} />
          <Button type="submit" busy={mutation.isPending} className="w-full">
            {tab === "login" ? "登录，开始创作" : "注册账号"}
          </Button>
        </form>
        <p className="text-xs muted mt-7 text-center">
          故事有长短，镜头跟着情节走。
        </p>
      </div>
      {showSample && <SampleComicDialog onClose={() => setShowSample(false)} />}
    </main>
  );
}
