import type {
  Asset,
  Character,
  CharacterInput,
  ComposeOptions,
  Credentials,
  EventInput,
  RealEvent,
  SequenceEdit,
  InspirationCandidate,
  InspirationResult,
  Job,
  JobCreated,
  Panel,
  PanelContent,
  PanelVersion,
  Project,
  ProjectInput,
  Pitch,
  SkillReference,
  SavedRender,
  Storyboard,
  StudioCapabilities,
  Token,
  Usage,
  User,
} from "./types";

// 仅允许公开的 API 地址进入前端构建，模型密钥不使用 VITE_ 前缀。
export type UpdateStatus = {
  enabled: boolean;
  current: string;
  available: string | null;
  queued: boolean;
  phase:
    | "idle"
    | "preparing"
    | "draining"
    | "installing"
    | "rolling_back"
    | "recovery_required"
    | "done"
    | "failed"
    | "checking_error";
};
export const baseURL = (import.meta.env.VITE_API_BASE_URL || "/api").replace(
  /\/$/,
  "",
);
const tokenKey = "comic-studio-token";
export const authEvent = "comic-studio-auth";
export function getToken() {
  return localStorage.getItem(tokenKey);
}
export function setToken(token: string | null) {
  if (token) localStorage.setItem(tokenKey, token);
  else localStorage.removeItem(tokenKey);
  window.dispatchEvent(new Event(authEvent));
}

export class ApiError extends Error {
  constructor(
    message: string,
    public detail: unknown,
    public status: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}
export function detailText(detail: unknown): string {
  if (typeof detail === "string") return detail;
  if (detail == null) return "";
  return JSON.stringify(detail, null, 2);
}

async function request(
  path: string,
  init: RequestInit = {},
): Promise<Response> {
  const headers = new Headers(init.headers);
  if (!headers.has("Accept")) headers.set("Accept", "application/json");
  const token = getToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  let response: Response;
  try {
    response = await fetch(`${baseURL}/${path.replace(/^\//, "")}`, {
      ...init,
      headers,
      signal: init.signal
        ? AbortSignal.any([init.signal, AbortSignal.timeout(180_000)])
        : AbortSignal.timeout(180_000),
    });
  } catch (error) {
    if (init.signal?.aborted) throw error;
    const detail =
      error instanceof DOMException && error.name === "TimeoutError"
        ? "请求超时，请稍后重试。生成任务可能仍在运行，请先刷新任务状态。"
        : "连接失败，请检查网络及后端服务后重试。";
    throw new ApiError("无法完成请求", detail, 0);
  }
  if (!response.ok) {
    const raw = await response.text();
    let detail: unknown = raw || response.statusText;
    try {
      const body: unknown = JSON.parse(raw);
      detail =
        body && typeof body === "object" && "detail" in body
          ? body.detail
          : body;
    } catch {
      /* 保留非 JSON 错误原文。 */
    }
    if (response.status === 401) {
      setToken(null);
      if (window.location.pathname !== "/login") {
        window.history.replaceState(null, "", "/login");
        window.dispatchEvent(new PopStateEvent("popstate"));
      }
    }
    throw new ApiError(
      `请求失败（${response.status}）`,
      detail,
      response.status,
    );
  }
  return response;
}
export async function apiFetch<T>(
  path: string,
  init: RequestInit = {},
): Promise<T> {
  const response = await request(path, init);
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}
function json(method: string, body?: unknown): RequestInit {
  return {
    method,
    headers: { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  };
}
function generationRequest(key: string): RequestInit {
  return { method: "POST", headers: { "Idempotency-Key": key } };
}
const projectPath = (id: number) => `/projects/${id}`;
const panelPath = (projectId: number, panelId: number) =>
  `${projectPath(projectId)}/panels/${panelId}`;

// 所有接口（包括鉴权资产下载）都从这里发出。
export const api = {
  capabilities: (signal?: AbortSignal) =>
    apiFetch<StudioCapabilities>("/studio/capabilities", { signal }),
  auth: {
    register: (body: Credentials) =>
      apiFetch<User>("/auth/register", json("POST", body)),
    login: (body: Credentials) =>
      apiFetch<Token>("/auth/login", json("POST", body)),
    me: (signal?: AbortSignal) => apiFetch<User>("/auth/me", { signal }),
  },
  projects: {
    list: (signal?: AbortSignal) =>
      apiFetch<Project[]>("/projects", { signal }),
    get: (id: number, signal?: AbortSignal) =>
      apiFetch<Project>(projectPath(id), { signal }),
    create: (body: ProjectInput) =>
      apiFetch<Project>("/projects", json("POST", body)),
    update: (id: number, body: Partial<ProjectInput>) =>
      apiFetch<Project>(projectPath(id), json("PATCH", body)),
    delete: (id: number) =>
      apiFetch<void>(projectPath(id), { method: "DELETE" }),
  },
  characters: {
    list: (id: number, signal?: AbortSignal) =>
      apiFetch<Character[]>(`${projectPath(id)}/characters`, { signal }),
    create: (id: number, body: CharacterInput) =>
      apiFetch<Character>(`${projectPath(id)}/characters`, json("POST", body)),
    update: (id: number, characterId: number, body: CharacterInput) =>
      apiFetch<Character>(
        `${projectPath(id)}/characters/${characterId}`,
        json("PATCH", body),
      ),
    delete: (id: number, characterId: number) =>
      apiFetch<void>(`${projectPath(id)}/characters/${characterId}`, {
        method: "DELETE",
      }),
    review: (id: number, character: Character) =>
      apiFetch<Character>(
        projectPath(id) + "/characters/" + character.id + "/review",
        json("PUT", {
          asset_id: character.reference_asset_id,
          approved: !character.approved,
        }),
      ),
    upload: (id: number, characterId: number, file: File) => {
      if (file.size > 10 * 1024 * 1024)
        return Promise.reject(
          new ApiError(
            "参考图上传失败",
            "参考图上限 10MB（10485760 字节）",
            413,
          ),
        );
      const data = new FormData();
      data.append("file", file);
      return apiFetch<Asset>(
        `${projectPath(id)}/characters/${characterId}/reference`,
        { method: "POST", body: data },
      );
    },
  },
  pitches: (body: {
    material: string;
    tone: string;
    batch: number;
    avoid: string[];
  }) => apiFetch<{ pitches: Pitch[] }>("/studio/pitches", json("POST", body)),
  inspiration: {
    generate: (id: number) =>
      apiFetch<InspirationResult>(`${projectPath(id)}/inspiration`, {
        method: "POST",
      }),
    apply: (id: number, candidate: InspirationCandidate) =>
      apiFetch<Storyboard>(
        `${projectPath(id)}/inspiration/apply`,
        json("POST", candidate),
      ),
  },
  events: {
    list: (signal?: AbortSignal) =>
      apiFetch<RealEvent[]>("/studio/events", { signal }),
    adapt: (id: string) =>
      apiFetch<Project>(
        "/studio/events/" + encodeURIComponent(id) + "/adapt",
        json("POST"),
      ),
    import: (body: EventInput) =>
      apiFetch<Project>("/studio/events/import", json("POST", body)),
  },
  storyboard: {
    sequence: (id: number, body: SequenceEdit) =>
      apiFetch<Storyboard>(projectPath(id) + "/sequence", json("POST", body)),
    get: (id: number, signal?: AbortSignal) =>
      apiFetch<Storyboard>(`${projectPath(id)}/storyboard`, { signal }),
    generate: (id: number) =>
      apiFetch<Storyboard>(`${projectPath(id)}/storyboard`, { method: "POST" }),
    update: (id: number, panelId: number, body: Partial<PanelContent>) =>
      apiFetch<Panel>(panelPath(id, panelId), json("PATCH", body)),
  },
  generation: {
    all: (id: number, key: string) =>
      apiFetch<JobCreated[]>(
        `${projectPath(id)}/generate`,
        generationRequest(key),
      ),
    panel: (id: number, panelId: number, key: string, regenerate = false) =>
      apiFetch<JobCreated>(
        `${panelPath(id, panelId)}/${regenerate ? "regenerate" : "generate"}`,
        generationRequest(key),
      ),
    referenceSample: (
      id: number,
      panelId: number,
      key: string,
      replaceJobId?: number,
    ) =>
      apiFetch<JobCreated>(`${projectPath(id)}/reference-sample`, {
        ...json("POST", { panel_id: panelId, replace_job_id: replaceJobId }),
        headers: { "Content-Type": "application/json", "Idempotency-Key": key },
      }),
    approveReferenceSample: (id: number, jobId: number) =>
      apiFetch<Panel>(`${projectPath(id)}/reference-sample/${jobId}/approve`, {
        method: "POST",
      }),
    useReference: (id: number, panelId: number) =>
      apiFetch<Panel>(`${panelPath(id, panelId)}/use-reference`, {
        method: "POST",
      }),
    jobs: (id: number, signal?: AbortSignal) =>
      apiFetch<Job[]>(`${projectPath(id)}/jobs`, { signal }),
  },
  versions: {
    list: (id: number, panelId: number, signal?: AbortSignal) =>
      apiFetch<PanelVersion[]>(`${panelPath(id, panelId)}/versions`, {
        signal,
      }),
    select: (id: number, panelId: number, versionId: number) =>
      apiFetch<Panel>(
        `${panelPath(id, panelId)}/versions/${versionId}/select`,
        { method: "POST" },
      ),
  },
  updateStatus: (signal?: AbortSignal) =>
    apiFetch<UpdateStatus>("/studio/updates", { signal }),
  confirmUpdate: (version: string) =>
    apiFetch<{ queued: boolean }>("/studio/updates", json("POST", { version })),
  usage: (signal?: AbortSignal) => apiFetch<Usage>("/usage", { signal }),
  compose: (id: number, options: ComposeOptions) =>
    apiFetch<Asset>(
      `${projectPath(id)}/compose?${new URLSearchParams({ overflow: options.overflow, vertical: String(options.vertical) })}`,
      json("POST", { layout: options.layout, bubbles: options.bubbles }),
    ),
  composeSlides: async (id: number, options: ComposeOptions) =>
    (
      await request(
        `${projectPath(id)}/compose/slides?${new URLSearchParams({ overflow: options.overflow, vertical: String(options.vertical) })}`,
        json("POST", { layout: "strip", bubbles: options.bubbles }),
      )
    ).blob(),
  latestRender: (id: number, signal?: AbortSignal) =>
    apiFetch<SavedRender | null>(`${projectPath(id)}/renders/latest`, {
      signal,
    }),
  asset: async (id: number, signal?: AbortSignal) =>
    (
      await request(`/assets/${id}`, { headers: { Accept: "image/*" }, signal })
    ).blob(),
  skills: (signal?: AbortSignal) =>
    apiFetch<SkillReference[]>("/skills", { signal }),
};
