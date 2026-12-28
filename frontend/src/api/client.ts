import { useBackendStore } from "@/stores/backend";
import type {
  AppSettings,
  Capabilities,
  ChunkSize,
  ConnectionTest,
  DiscoveryResult,
  Flashcard,
  KnowledgeGap,
  LocalModel,
  Plan,
  ProjectBrief,
  ProjectDetail,
  ReadingSession,
  NetworkReport,
  ProgressSummary,
  RuntimeInfo,
  RuntimeLocation,
  RuntimeProgress,
  RuntimeStatus,
  SettingsUpdate,
  SocraticMessage,
} from "./types";

/**
 * The API version this frontend expects.
 *
 * The desktop app runs a compiled backend that is built separately, so it is
 * easy to end up with a new screen on an old backend — which answers "Not
 * Found" to every new route.  The number lets the screens say that plainly.
 */
export const BACKEND_API_VERSION = 5;

/**
 * The address the API is reached at.
 *
 * Normally the SPA and the API share an origin (nginx proxies /api), so this
 * is empty.  A desktop build can point it at a backend on the same machine.
 */
export function baseUrl(): string {
  const stored = useBackendStore.getState().baseUrl;
  return stored || import.meta.env.VITE_API_BASE_URL || "";
}

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
    this.name = "ApiError";
  }
}

/**
 * Make an address the backend gave us usable in this page.
 *
 * The backend describes figures as `/media/<project>/<file>`. In the browser
 * that is the page's own origin; in the desktop app the page is served from
 * `tauri://localhost`, so a root-relative path is looked for inside the app
 * bundle and the image comes back as nothing.
 */
export function assetUrl(url: string, base = baseUrl()): string {
  if (!url) return url;
  // Anything with a scheme of its own is already addressable.
  if (/^[a-z][a-z0-9+.-]*:/i.test(url) || url.startsWith("//")) return url;

  const root = base || baseUrl();
  if (!root) return url;

  return `${root}${url.startsWith("/") ? "" : "/"}${url}`;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${baseUrl()}${path}`, {
    ...init,
    headers: {
      ...(init?.body instanceof FormData ? {} : { "Content-Type": "application/json" }),
      ...(init?.headers ?? {}),
    },
  });

  if (!response.ok) {
    let detail = `Request failed (${response.status})`;
    try {
      const body = await response.json();
      if (typeof body?.detail === "string") detail = body.detail;
      else if (Array.isArray(body?.detail)) {
        detail = body.detail.map((d: { msg: string }) => d.msg).join("; ");
      }
    } catch {
      // A proxy (nginx) answers with an HTML error page, so the status code
      // is all we have. Spell out the common ones.
      if (response.status === 413) {
        detail = "The file is too large for the server to accept.";
      } else if (response.status === 502) {
        detail = "The backend is not reachable.";
      }
    }
    throw new ApiError(response.status, detail);
  }

  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export const api = {
  getProgress: () => request<ProgressSummary>("/api/progress"),

  health: () =>
    request<{
      status: string;
      llm_model: string | null;
      llm_configured?: boolean;
      llm_detail?: string;
    }>("/api/health"),

  listProjects: () => request<ProjectBrief[]>("/api/projects"),

  getProject: (id: number) => request<ProjectDetail>(`/api/projects/${id}`),

  createTopic: (topic: string, level: string, lessons: number) =>
    request<ProjectBrief>("/api/projects/topic", {
      method: "POST", body: JSON.stringify({ topic, level, lessons }),
    }),

  draftCards: (chapterId: number) =>
    request<Flashcard[]>(`/api/anki/draft/${chapterId}`, { method: "POST" }),

  sendCards: (deck: string, cards: Flashcard[]) =>
    request<{ added: number; skipped: number }>("/api/anki/send", {
      method: "POST", body: JSON.stringify({ deck, cards }),
    }),

  uploadProject: (
    file: File,
    title?: string,
    options?: {
      extractor?: string;
      device?: string;
      modelPath?: string;
      mineruTier?: string;
    },
  ) => {
    const form = new FormData();
    form.append("file", file);
    if (title) form.append("title", title);
    if (options?.extractor) form.append("extractor", options.extractor);
    if (options?.device) form.append("device", options.device);
    if (options?.mineruTier) form.append("mineru_tier", options.mineruTier);
    if (options?.modelPath !== undefined) {
      form.append("model_path", options.modelPath);
    }
    return request<ProjectBrief>("/api/projects", { method: "POST", body: form });
  },

  deleteProject: (id: number) =>
    request<void>(`/api/projects/${id}`, { method: "DELETE" }),

  // The original PDF and the extracted text.
  originalDocumentUrl: (id: number) => `${baseUrl()}/api/projects/${id}/document`,
  extractedTextUrl: (id: number) => `${baseUrl()}/api/projects/${id}/text`,

  reindexProject: (id: number) =>
    request<{ indexed: number; chapters?: number; skipped?: string }>(
      `/api/projects/${id}/reindex`,
      { method: "POST" },
    ),

  generatePlan: (id: number, chunkSize: ChunkSize, pace?: string, local = true) =>
    request<Plan>(`/api/projects/${id}/plan`, {
      method: "POST",
      body: JSON.stringify({ chunk_size: chunkSize, pace: pace ?? null, local }),
    }),

  startSession: (projectId: number, planSessionId?: number) =>
    request<ReadingSession>(`/api/sessions/project/${projectId}`, {
      method: "POST",
      body: JSON.stringify({ plan_session_id: planSessionId ?? null }),
    }),

  getSession: (sessionId: number) =>
    request<ReadingSession>(`/api/sessions/${sessionId}`),

  listMessages: (sessionId: number) =>
    request<SocraticMessage[]>(`/api/sessions/${sessionId}/messages`),

  getSessionContext: (sessionId: number) =>
    request<{
      retrieved: {
        text: string;
        chapter_title: string;
        page_start: number;
        page_end: number;
        score: number;
      }[];
    }>(`/api/sessions/${sessionId}/context`),

  listGaps: (projectId: number) =>
    request<KnowledgeGap[]>(`/api/projects/${projectId}/gaps`),

  createGap: (
    projectId: number,
    payload: { text: string; detail?: string; chapter_id?: number | null },
  ) =>
    request<KnowledgeGap>(`/api/projects/${projectId}/gaps`, {
      method: "POST",
      body: JSON.stringify({
        text: payload.text,
        detail: payload.detail ?? "",
        chapter_id: payload.chapter_id ?? null,
        session_id: null,
      }),
    }),

  updateGap: (
    projectId: number,
    gapId: number,
    payload: { resolved?: boolean; text?: string; detail?: string },
  ) =>
    request<KnowledgeGap>(`/api/projects/${projectId}/gaps/${gapId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  deleteGap: (projectId: number, gapId: number) =>
    request<void>(`/api/projects/${projectId}/gaps/${gapId}`, { method: "DELETE" }),

  // --- Settings --------------------------------------------------------
  getSettings: () => request<AppSettings>("/api/settings"),

  updateSettings: (values: SettingsUpdate) =>
    request<AppSettings>("/api/settings", {
      method: "PUT",
      body: JSON.stringify(values),
    }),

  installMineru: () => request<{ detail: string }>("/api/settings/mineru/install", { method: "POST" }),

  getMineruProgress: () =>
    request<{ active: boolean; phase: string; elapsed: number }>("/api/settings/mineru/progress"),

  getCapabilities: () => request<Capabilities>("/api/settings/capabilities"),

  discoverModels: (payload: {
    provider?: string;
    base_url?: string;
    api_key?: string;
  }) =>
    request<DiscoveryResult>("/api/settings/discover-models", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  testConnection: (payload: {
    provider?: string;
    base_url?: string;
    api_key?: string;
    model?: string;
    model_override?: boolean;
  }) =>
    request<ConnectionTest>("/api/settings/test-connection", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getLocalModels: () => request<{ data: LocalModel[] }>("/api/settings/local-models"),

  getRuntime: (build?: string) =>
    request<RuntimeInfo>(
      `/api/settings/runtime${build ? `?build=${encodeURIComponent(build)}` : ""}`,
    ),

  // The install answers 200 even when it failed, with the reason in
  // `detail`, so a failure is raised here instead of being painted green.
  checkDownloadSources: () =>
    request<NetworkReport>("/api/settings/runtime/network"),

  getRuntimeProgress: () =>
    request<RuntimeProgress>("/api/settings/runtime/progress"),

  browseFolder: (path: string) =>
    request<{
      path: string;
      parent: string | null;
      directories: { name: string; path: string }[];
      files: { name: string; path: string }[];
    }>(
      `/api/settings/browse${path ? `?path=${encodeURIComponent(path)}` : ""}`,
    ),

  installRuntime: async (build: string) => {
    const result = await request<{
      ok: boolean;
      build: string;
      detail: string;
      already_installed?: boolean;
      status: RuntimeStatus;
    }>("/api/settings/runtime/install", {
      method: "POST",
      body: JSON.stringify({ build }),
    });
    if (!result.ok) throw new ApiError(500, result.detail);
    return result;
  },

  removeRuntime: async () => {
    const result = await request<{
      ok: boolean;
      detail: string;
      status: RuntimeStatus;
    }>("/api/settings/runtime/remove", { method: "POST" });
    if (!result.ok) throw new ApiError(500, result.detail);
    return result;
  },

  setRuntimeLocation: async (path: string) => {
    return await request<RuntimeLocation & { status: RuntimeStatus }>(
      "/api/settings/runtime/location",
      { method: "POST", body: JSON.stringify({ path }) },
    );
  },

  downloadExtractorModels: (extractor: string, modelPath?: string) =>
    request<{ ok: boolean; extractor: string; path: string; detail: string }>(
      "/api/settings/extractor/download",
      { method: "POST", body: JSON.stringify({ extractor, model_path: modelPath }) },
    ),

  unloadLocalModel: () =>
    request<{ ok: boolean; detail: string; provider?: string }>(
      "/api/settings/unload",
      { method: "POST" },
    ),
};
