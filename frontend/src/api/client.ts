import type {
  AppSettings,
  CatalogueModel,
  ChunkSize,
  KnowledgeGap,
  LocalModel,
  Plan,
  ProjectBrief,
  ProjectDetail,
  ProviderPreset,
  ReadingSession,
  SettingsUpdate,
  SocraticMessage,
} from "./types";

export const BASE = import.meta.env.VITE_API_BASE_URL ?? "";

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
    this.name = "ApiError";
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${BASE}${path}`, {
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
  health: () => request<{ status: string; llm_model: string | null }>("/api/health"),

  listProjects: () => request<ProjectBrief[]>("/api/projects"),

  getProject: (id: number) => request<ProjectDetail>(`/api/projects/${id}`),

  uploadProject: (file: File, title?: string) => {
    const form = new FormData();
    form.append("file", file);
    if (title) form.append("title", title);
    return request<ProjectBrief>("/api/projects", { method: "POST", body: form });
  },

  deleteProject: (id: number) =>
    request<void>(`/api/projects/${id}`, { method: "DELETE" }),

  generatePlan: (id: number, chunkSize: ChunkSize, pace?: string) =>
    request<Plan>(`/api/projects/${id}/plan`, {
      method: "POST",
      body: JSON.stringify({ chunk_size: chunkSize, pace: pace ?? null }),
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

  reindexProject: (projectId: number) =>
    request<{ indexed: number; chapters?: number; skipped?: string }>(
      `/api/projects/${projectId}/reindex`,
      { method: "POST" },
    ),

  // --- Settings --------------------------------------------------------
  getSettings: () => request<AppSettings>("/api/settings"),

  updateSettings: (values: SettingsUpdate) =>
    request<AppSettings>("/api/settings", {
      method: "PUT",
      body: JSON.stringify(values),
    }),

  getModelCatalogue: () =>
    request<{ providers: Record<string, ProviderPreset>; models: CatalogueModel[] }>(
      "/api/settings/models",
    ),

  getAvailableModels: () =>
    request<{ data: string[]; configured_model: string }>(
      "/api/settings/available-models",
    ),

  getLocalModels: () => request<{ data: LocalModel[] }>("/api/settings/local-models"),

  unloadLocalModel: () =>
    request<{ ok: boolean; detail: string; provider?: string }>(
      "/api/settings/unload",
      { method: "POST" },
    ),

  applyCatalogueModel: (modelId: string) =>
    request<AppSettings>(`/api/settings/apply-catalogue/${modelId}`, {
      method: "POST",
    }),
};
