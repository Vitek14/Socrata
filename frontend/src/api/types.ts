export type ChunkSize = "small" | "medium" | "large";

export interface ProjectBrief {
  id: number;
  title: string;
  source_filename: string;
  source_kind: "pdf" | "topic";
  status: "parsing" | "ready" | "failed";
  error: string | null;
  page_count: number;
  indexed_chunks: number;
  indexed_at: string | null;
  created_at: string;
}

export interface LocalModel {
  id: string;
  source?: string;
  sleeping?: boolean;
  processing?: boolean;
  size?: number;
  expires_at?: string;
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

export interface SocraticMessage {
  id: number;
  role: "user" | "assistant";
  content: string;
  turn: number;
  // question | answer | closing | task | check | covered | retrieved
  kind: string;
  created_at: string;
}

export interface Flashcard {
  front: string;
  back: string;
}

export interface ProjectDetail extends ProjectBrief {
  parser: string;
  extraction_warning: string;
  topic: string;
  outline: { title: string; level: number; page: number }[];
  chapters: Chapter[];
  images: ImageAsset[];
  plan: Plan | null;
  sessions: ReadingSession[];
  gaps: KnowledgeGap[];
}

// --- Settings ------------------------------------------------------------
export interface AppSettings {
  provider: string;
  base_url: string;
  api_key_set: boolean;
  model: string;
  model_override: boolean;
  auto_unload: boolean;
  unload_after_seconds: number;
  vector_search_enabled: boolean;
  embedding_model: string;
  retrieval_top_k: number;
  extractor: string;
  extractor_model_path: string;
  mineru_model_path: string;
  extractor_device: string;
  mineru_tier: string;
  mineru_local: boolean;
  formula_enrichment: boolean;
  socratic_language: string;
  context_chars: number;
  projects_dir: string;
  documents_dir: string;
  updated_at: string;
}

export interface SettingsUpdate {
  provider?: string;
  base_url?: string;
  api_key?: string;
  model?: string;
  model_override?: boolean;
  auto_unload?: boolean;
  unload_after_seconds?: number;
  vector_search_enabled?: boolean;
  embedding_model?: string;
  retrieval_top_k?: number;
  extractor?: string;
  extractor_model_path?: string;
  mineru_model_path?: string;
  extractor_device?: string;
  mineru_tier?: string;
  mineru_local?: boolean;
  formula_enrichment?: boolean;
  socratic_language?: string;
  context_chars?: number;
  projects_dir?: string;
  documents_dir?: string;
}

// --- Discovery -----------------------------------------------------------
export interface DiscoveredModel {
  id: string;
  source: string;
  loaded: boolean;
  size: number | null;
  details: {
    context?: number | null;
    parameters?: string;
    family?: string;
    architecture?: unknown;
    capabilities?: string[];
  };
}

export interface DiscoveryResult {
  ok: boolean;
  detail: string;
  endpoint: string;
  data: DiscoveredModel[];
  configured_model?: string;
  model_override?: boolean;
}

export interface DeviceInfo {
  device: string;
  available: string[];
  cuda_available: boolean;
  cuda_devices: string[];
  vulkan_available: boolean;
  torch_available: boolean;
  detail: string;
}

export interface ExtractorInfo {
  extractor: string;
  label: string;
  installed: boolean;
  model_path: string;
  model_path_exists: boolean;
  cache_dir: string;
  models_present: boolean;
  detail: string;
  install: string;
  homepage: string;
  models_page: string;
  note: string;
}

export interface RuntimeBuild {
  id: string;
  label: string;
  detail: string;
  index: string;
  cuda: string;
  needs_gpu: boolean;
  packages: string[];
  driver: string;
}

export interface RuntimeStatus {
  library_dir: string;
  installed_build: string;
  installed_builds: string[];
  torch_available: boolean;
  cuda_available: boolean;
  cuda_devices: string[];
  torch_version: string;
  torch_cuda: string;
  selected_build: string;
  needs_install: boolean;
  detail: string;
}

/** Where the extraction libraries are installed. */
export interface RuntimeLocation {
  path: string;
  default: string;
  custom: boolean;
  from_environment: boolean;
  writable: boolean;
}

export interface RuntimeInfo {
  status: RuntimeStatus;
  builds: RuntimeBuild[];
  location: RuntimeLocation;
}

/** One step of a network test. */
export interface NetworkStep {
  step: string;
  ok: boolean;
  detail: string;
}

/** The result of testing one download source. */
export interface NetworkSource {
  label: string;
  url: string;
  host: string;
  ok: boolean;
  steps: NetworkStep[];
}

export interface NetworkReport {
  sources: NetworkSource[];
  summary: string;
}

/** What the install in flight is doing. */
export interface RuntimeProgress {
  active: boolean;
  build?: string;
  phase?: string;
  package?: string;
  downloaded?: number;
  total?: number;
  started?: number;
  updated?: number;
}

export interface Capabilities {
  devices: DeviceInfo;
  gpus?: {
    names: string[];
    nvidia: boolean;
    driver: string;
    tool: string;
    detail: string;
  };
  cuda_note?: string;
  model_path?: string;
  extractor_device: string;
  mineru_available: boolean;
  mineru_tier: string;
  mineru_python: string;
  mineru_detail?: string;
  extractors: string[];
  default_extractor: string;
  extractor_info?: ExtractorInfo[];
  storage_dir: string;
  library_dir?: string;
  backend_url: string;
  api_version?: number;
}

export interface ConnectionTest {
  ok: boolean;
  detail: string;
  elapsed_ms: number;
  provider?: string;
  base_url?: string;
  model?: string;
}

// --- Progress ------------------------------------------------------------
export interface ProgressTotals {
  projects: number;
  chapters: number;
  chapters_done: number;
  sessions: number;
  sessions_completed: number;
  objectives_total: number;
  objectives_covered: number;
  gaps_open: number;
  gaps_resolved: number;
  exercises: number;
  exercises_passed: number;
  study_days: number;
  streak_days: number;
}

export interface ProjectProgress {
  id: number;
  title: string;
  status: string;
  chapters: number;
  chapters_done: number;
  sessions: number;
  sessions_completed: number;
  objectives_total: number;
  objectives_covered: number;
  gaps_open: number;
  gaps_resolved: number;
  exercises: number;
  exercises_passed: number;
  last_studied: string | null;
}

export interface ProgressSummary {
  totals: ProgressTotals;
  projects: ProjectProgress[];
  activity: { date: string; count: number }[];
}
