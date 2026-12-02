export type ChunkSize = "small" | "medium" | "large";

export interface ProjectBrief {
  id: number;
  title: string;
  source_filename: string;
  status: "parsing" | "ready" | "failed";
  error: string | null;
  page_count: number;
  indexed_chunks: number;
  indexed_at: string | null;
  created_at: string;
}

export interface Chapter {
  id: number;
  project_id: number;
  index: number;
  title: string;
  start_page: number;
  end_page: number;
  text: string;
  headings: { title: string; level: number; page: number }[];
  learning_objectives: string[];
}

export interface ImageAsset {
  id: number;
  project_id: number;
  chapter_id: number | null;
  page_number: number;
  bbox: number[];
  path: string;
  url: string;
  caption: string;
}

export interface PlanSession {
  id: number;
  order: number;
  title: string;
  chapter_indexes: number[];
  chapter_ids: number[];
  page_start: number;
  page_end: number;
  estimated_minutes: number;
  objectives: string[];
}

export interface Plan {
  id: number;
  project_id: number;
  chunk_size: ChunkSize;
  model: string;
  created_at: string;
  sessions: PlanSession[];
}

export interface ReadingSession {
  id: number;
  project_id: number;
  plan_session_id: number;
  chapter_id: number;
  status: "in_progress" | "completed";
  current_turn: number;
  summary: string;
  created_at: string;
  chapter: Chapter | null;
  plan_session: PlanSession | null;
  covered_objectives: string[];
}

export interface KnowledgeGap {
  id: number;
  project_id: number;
  chapter_id: number | null;
  session_id: number | null;
  text: string;
  detail: string;
  source: "manual" | "detected";
  resolved: boolean;
  created_at: string;
  chapter_title: string | null;
}

export interface ProjectDetail extends ProjectBrief {
  outline: { title: string; level: number; page: number }[];
  chapters: Chapter[];
  images: ImageAsset[];
  plan: Plan | null;
  sessions: ReadingSession[];
  gaps: KnowledgeGap[];
}

export interface SocraticMessage {
  id: number;
  role: "user" | "assistant";
  content: string;
  turn: number;
  kind: "question" | "answer" | "closing";
  created_at: string;
}

// --- Settings ------------------------------------------------------------
export interface AppSettings {
  provider: string;
  base_url: string;
  api_key_set: boolean;
  model: string;
  model_id: string;
  auto_unload: boolean;
  unload_after_seconds: number;
  vector_search_enabled: boolean;
  embedding_model: string;
  retrieval_top_k: number;
  updated_at: string;
}

export interface SettingsUpdate {
  provider?: string;
  base_url?: string;
  api_key?: string;
  model?: string;
  model_id?: string;
  auto_unload?: boolean;
  unload_after_seconds?: number;
  vector_search_enabled?: boolean;
  embedding_model?: string;
  retrieval_top_k?: number;
}

export interface ProviderPreset {
  label: string;
  base_url: string;
  api_key_needed: string;
  notes: string;
}

export interface CatalogueModel {
  id: string;
  name: string;
  provider: string;
  family: string;
  parameters: string;
  size_hint: string;
  context_hint: string;
  notes: string;
  download_url: string;
  download_command: string;
  cloud_id: string;
  tags: string[];
}

export interface LocalModel {
  id: string;
  source?: string;
  sleeping?: boolean;
  processing?: boolean;
  size?: number;
  expires_at?: string;
}
