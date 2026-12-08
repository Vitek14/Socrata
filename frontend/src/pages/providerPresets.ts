/** The providers Socrata can talk to, and how to reach them. */
export interface ProviderPreset {
  id: string;
  label: string;
  baseUrl: string;
  apiKeyNeeded: "yes" | "no" | "maybe";
  notes: string;
  /** Whether the provider can list its own models. */
  discoverable: boolean;
  /** Where the models come from, for the "download" hint. */
  downloadHint?: string;
}

export const PROVIDERS: ProviderPreset[] = [
  {
    id: "llamacpp",
    label: "llama.cpp (local server)",
    baseUrl: "http://127.0.0.1:9931/v1",
    apiKeyNeeded: "no",
    notes:
      "A llama.cpp server started with --models-preset. It can list the models it has, and loads them on demand.",
    discoverable: true,
    downloadHint:
      "Start a llama.cpp server that has models loaded (llama-server --models-preset <file>), then press Retrieve models.",
  },
  {
    id: "ollama",
    label: "Ollama (local)",
    baseUrl: "http://127.0.0.1:11434/v1",
    apiKeyNeeded: "no",
    notes: "A local Ollama daemon, through its OpenAI-compatible endpoint.",
    discoverable: true,
    downloadHint: "ollama pull <model>",
  },
  {
    id: "ollama_cloud",
    label: "Ollama (cloud)",
    baseUrl: "https://ollama.com/v1",
    apiKeyNeeded: "maybe",
    notes:
      "The hosted Ollama service. Needs an API key for private models; the public catalogue can be listed without one.",
    discoverable: true,
    downloadHint: "ollama signin, then ollama pull <model>",
  },
  {
    id: "openrouter",
    label: "OpenRouter (cloud)",
    baseUrl: "https://openrouter.ai/api/v1",
    apiKeyNeeded: "yes",
    notes: "A directory of hosted models. Needs an API key.",
    discoverable: false,
    downloadHint:
      "Browse the catalogue at https://openrouter.ai/models and copy the model id.",
  },
  {
    id: "custom",
    label: "Custom OpenAI-compatible endpoint",
    baseUrl: "",
    apiKeyNeeded: "maybe",
    notes: "Anything that speaks /v1/chat/completions.",
    discoverable: false,
  },
];

export function findProvider(id: string): ProviderPreset | undefined {
  return PROVIDERS.find((provider) => provider.id === id);
}

/** The extractors Socrata can use to read a PDF. */
export const EXTRACTORS = [
  {
    id: "docling",
    label: "Docling",
    description:
      "The default. Fast, good with headings and tables. Runs on the CPU or the GPU.",
    needsModelPath: true,
  },
  {
    id: "mineru",
    label: "MinerU",
    description:
      "Heavier, better with formulas and complex layouts. Runs in its own environment.",
    needsModelPath: true,
  },
];

export function findExtractor(id: string) {
  return EXTRACTORS.find((extractor) => extractor.id === id);
}

/** The inference runners the backend can use. */
export const DEVICES = [
  { id: "auto", label: "Automatic", description: "Use the GPU when there is one" },
  { id: "cpu", label: "CPU", description: "Always on the processor" },
  { id: "cuda", label: "CUDA", description: "NVIDIA GPU through PyTorch" },
  { id: "vulkan", label: "Vulkan", description: "Any GPU through llama.cpp" },
];

export const MINERU_TIERS = [
  { id: "flash", label: "Flash" },
  { id: "basic", label: "Basic" },
  { id: "standard", label: "Standard" },
  { id: "advanced", label: "Advanced" },
];

/**
 * The language the questions are asked in.
 *
 * "auto" follows the document, which is what a paper in Russian needs; the
 * rest are for reading in one language and being questioned in another.
 */
export const LANGUAGES = [
  { id: "auto", label: "The document's language" },
  { id: "en", label: "English" },
  { id: "ru", label: "Russian" },
  { id: "uk", label: "Ukrainian" },
  { id: "de", label: "German" },
  { id: "fr", label: "French" },
  { id: "es", label: "Spanish" },
  { id: "pt", label: "Portuguese" },
  { id: "it", label: "Italian" },
  { id: "pl", label: "Polish" },
  { id: "tr", label: "Turkish" },
  { id: "zh", label: "Chinese" },
  { id: "ja", label: "Japanese" },
  { id: "ko", label: "Korean" },
  { id: "ar", label: "Arabic" },
] as const;
