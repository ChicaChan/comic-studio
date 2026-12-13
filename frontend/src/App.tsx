import { useEffect, useSyncExternalStore } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, authEvent, getToken, setToken } from "./lib/api";
import { navigate, usePathname } from "./lib/navigation";
import { Button, QueryError, Spinner } from "./components/ui";
import { LoginPage } from "./pages/LoginPage";
import { UpdatePanel } from "./components/UpdatePanel";
import { ProjectsPage } from "./pages/ProjectsPage";
import { WorkspacePage } from "./pages/WorkspacePage";

function subscribeAuth(callback: () => void) {
  window.addEventListener(authEvent, callback);
  window.addEventListener("storage", callback);
  return () => {
    window.removeEventListener(authEvent, callback);
    window.removeEventListener("storage", callback);
  };
}

function AppHeader() {
  const client = useQueryClient();
  const user = useQuery({
    queryKey: ["me"],
    queryFn: ({ signal }) => api.auth.me(signal),
    staleTime: Infinity,
  });
  return (
    <>
      <header className="app-header">
        <div className="app-header-inner">
          <a
            href="/"
            className="brand"
            onClick={(event) => {
              event.preventDefault();
              navigate("/");
            }}
          >
            <span className="brand-mark">漫</span>漫画工坊
          </a>
          <div className="flex items-center gap-4">
            <span className="user-email">
              {user.isPending ? "正在读取账号…" : user.data?.email}
            </span>
            <Button
              variant="ghost"
              onClick={() => {
                setToken(null);
                client.clear();
                navigate("/login", true);
              }}
            >
              退出登录
            </Button>
          </div>
        </div>
      </header>
      {user.error && (
        <div className="page-container py-3">
          <QueryError error={user.error} />
        </div>
      )}
    </>
  );
}

function SkillsReference() {
  const skills = useQuery({
    queryKey: ["skills"],
    queryFn: ({ signal }) => api.skills(signal),
    enabled: false,
    staleTime: Infinity,
  });
  return (
    <details
      className="skills-reference"
      onToggle={(event) => {
        if (event.currentTarget.open && !skills.data) void skills.refetch();
      }}
    >
      <summary>查看分镜知识参考</summary>
      {skills.isFetching ? (
        <Spinner label="读取中…" />
      ) : skills.error ? (
        <QueryError error={skills.error} />
      ) : (
        <div>
          {skills.data?.map((skill) => (
            <article key={skill.name}>
              <h3>{skill.description || "四格分镜知识"}</h3>
              <pre>{skill.content}</pre>
            </article>
          ))}
        </div>
      )}
    </details>
  );
}

export function App() {
  const token = useSyncExternalStore(subscribeAuth, getToken);
  const path = usePathname();
  const client = useQueryClient();
  useEffect(() => {
    if (!token && path !== "/login") navigate("/login", true);
    if (token && path === "/login") navigate("/", true);
  }, [token, path]);
  useEffect(() => {
    if (!token) client.clear();
  }, [token, client]);
  if (!token) return <LoginPage />;
  if (path === "/login")
    return (
      <main className="page-container">
        <Spinner label="进入创作书架…" />
      </main>
    );
  const match = /^\/p\/(\d+)\/?$/.exec(path);
  const projectId = match ? Number(match[1]) : 0;
  return (
    <>
      <AppHeader />
      {path === "/" ? (
        <ProjectsPage />
      ) : Number.isSafeInteger(projectId) && projectId > 0 ? (
        <WorkspacePage key={projectId} projectId={projectId} />
      ) : (
        <main className="page-container">
          <h1>没有找到这个页面</h1>
          <p className="muted my-4">可以返回项目列表，继续你的故事。</p>
          <Button onClick={() => navigate("/")}>返回项目列表</Button>
        </main>
      )}
      <footer className="app-footer">
        <span>漫画工坊 · 给灵感一个画面</span>
        <UpdatePanel />
        <SkillsReference />
      </footer>
    </>
  );
}
