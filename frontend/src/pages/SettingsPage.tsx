import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, BACKEND_API_VERSION } from "@/api/client";
import type { SettingsUpdate } from "@/api/types";
import { Layout, ErrorNote, Spinner, StatusBadge } from "@/components/Layout";
import { AppearanceControls } from "@/components/AppearanceControls";
import { FolderPicker } from "@/components/FolderPicker";
import { RuntimeLibraries } from "@/components/RuntimeLibraries";
import { MineruSetup } from "@/components/MineruSetup";
import { Introduction } from "@/components/Introduction";
import { useLocation } from "react-router-dom";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { SHORTCUT_ROWS } from "@/hooks/useShortcuts";
import { useBackendStore } from "@/stores/backend";
import { cn } from "@/lib/utils";
import {
  desktopBackendStatus,
  desktopRestartBackend,
  isDesktop,
} from "@/lib/desktop";
import {
  devicesFor,
  EXTRACTORS,
  LANGUAGES,
  MINERU_TIERS,
  PROVIDERS,
  findExtractor,
  findProvider,
} from "./providerPresets";

export function SettingsPage() {
  const queryClient = useQueryClient();

  const settings = useQuery({ queryKey: ["settings"], queryFn: api.getSettings });
  const capabilities = useQuery({
    queryKey: ["capabilities"],
    queryFn: api.getCapabilities,
  });
  const localModels = useQuery({
    queryKey: ["local-models"],
    queryFn: api.getLocalModels,
    refetchInterval: 15000,
  });

  // The desktop shell runs the backend itself, so it can say how that went
  // and where the backend keeps its files.
  const desktopBackend = useQuery({
    queryKey: ["desktop-backend"],
    queryFn: desktopBackendStatus,
    enabled: isDesktop(),
    refetchInterval: (query) => (query.state.data?.ready ? false : 1000),
  });

  const restartBackend = useMutation({
    mutationFn: desktopRestartBackend,
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["desktop-backend"] });
    },
  });

  const [draft, setDraft] = useState<SettingsUpdate>({});
  const [apiKey, setApiKey] = useState("");
  const [modelOverride, setModelOverride] = useState(false);
  const [discovered, setDiscovered] = useState<
    { id: string; source: string; loaded: boolean; details: Record<string, unknown> }[]
  >([]);
  const [discoverNote, setDiscoverNote] = useState("");

  const backendUrl = useBackendStore((state) => state.baseUrl);
  const setBackendUrl = useBackendStore((state) => state.setBaseUrl);
  const resetBackendUrl = useBackendStore((state) => state.reset);
  const [backendNote, setBackendNote] = useState("");

  useEffect(() => {
    if (settings.data) {
      // Downloading weights also refreshes this query. Keep unrelated edits.
      setModelOverride(settings.data.model_override);
    }
  }, [settings.data?.model_override]);

  const save = useMutation({
    mutationFn: () =>
      api.updateSettings({
        ...draft,
        model_override: modelOverride,
        ...(apiKey ? { api_key: apiKey } : {}),
      }),
    onSuccess: async () => {
      setDraft({});
      setApiKey("");
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["settings"] }),
        queryClient.invalidateQueries({ queryKey: ["capabilities"] }),
      ]);
    },
  });

  const discover = useMutation({
    mutationFn: () =>
      api.discoverModels({
        provider: draft.provider ?? settings.data?.provider,
        base_url: draft.base_url ?? settings.data?.base_url,
        api_key: apiKey || undefined,
      }),
    onSuccess: (result) => {
      setDiscovered(result.data ?? []);
      setDiscoverNote(
        result.ok
          ? `${result.data?.length ?? 0} model(s) from ${result.endpoint}`
          : result.detail,
      );
    },
    onError: (error) => setDiscoverNote((error as Error).message),
  });

  const test = useMutation({
    mutationFn: () =>
      api.testConnection({
        provider: draft.provider ?? settings.data?.provider,
        base_url: draft.base_url ?? settings.data?.base_url,
        api_key: apiKey || undefined,
        model: draft.model ?? settings.data?.model,
        model_override: modelOverride,
      }),
    onSuccess: (result) =>
      setDiscoverNote(
        result.ok
          ? `Connected in ${result.elapsed_ms} ms — ${result.detail}`
          : `Failed: ${result.detail}`,
      ),
    onError: (error) => setDiscoverNote((error as Error).message),
  });

  const unload = useMutation({
    mutationFn: () => api.unloadLocalModel(),
    onSuccess: async (result) => {
      setDiscoverNote(result.detail);
      await queryClient.invalidateQueries({ queryKey: ["local-models"] });
    },
    onError: (error) => setDiscoverNote((error as Error).message),
  });

  const downloadModels = useMutation({
    mutationFn: async (extractor: string) => {
      // The models go where the settings say they go, so a folder that was
      // typed but not saved would put them somewhere the extractor will
      // never look.  Save first, then download.
      if (draft.extractor_model_path !== undefined) {
        await api.updateSettings({
          extractor_model_path: draft.extractor_model_path,
        });
        setDraft((previous) => {
          const next = { ...previous };
          delete next.extractor_model_path;
          return next;
        });
      }

      return api.downloadExtractorModels(extractor);
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["capabilities"] });
      await queryClient.invalidateQueries({ queryKey: ["settings"] });
    },
  });

  const value = <K extends keyof SettingsUpdate>(
    key: K,
    fallback: NonNullable<SettingsUpdate[K]>,
  ): NonNullable<SettingsUpdate[K]> =>
    draft[key] !== undefined ? (draft[key] as NonNullable<SettingsUpdate[K]>) : fallback;

  const current = settings.data;
  const location = useLocation();
  useEffect(() => {
    if (!current || location.hash !== "#provider") return;
    const field = document.getElementById("provider");
    field?.scrollIntoView({ block: "center" });
    field?.focus();
  }, [location.key, Boolean(current)]);
  const provider = findProvider(value("provider", current?.provider ?? "llamacpp"));
  const extractor = findExtractor(value("extractor", current?.extractor ?? "docling"));
  const devices = capabilities.data?.devices;
  const runners = devicesFor(extractor?.id);
  const pathKey = extractor?.id === "mineru" ? "mineru_model_path" : "extractor_model_path";

  const canDiscover = provider?.discoverable ?? false;
  const dirty =
    Object.keys(draft).length > 0 || apiKey.length > 0 || modelOverride !== (current?.model_override ?? false);

  const extractorOptions = useMemo(() => EXTRACTORS, []);

  if (settings.isLoading) {
    return (
      <Layout title="Settings">
        <Spinner label="Loading settings…" />
      </Layout>
    );
  }

  if (settings.isError || !current) {
    return (
      <Layout title="Settings" back={{ to: "/", label: "All projects" }}>
        <ErrorNote>
          {(settings.error as Error)?.message ?? "Could not load settings"}
        </ErrorNote>
      </Layout>
    );
  }

  return (
    <Layout
      title="Settings"
      back={{ to: "/", label: "All projects" }}
      subtitle="Choose the model that questions you, and how Socrata reads your documents."
      actions={<>
        <Introduction replay />
        <Button
          onClick={() => save.mutate()}
          disabled={save.isPending || !dirty}
        >
          {save.isPending ? "Saving…" : "Save changes"}
        </Button>
      </>}
    >
      {save.isError ? <ErrorNote>{(save.error as Error).message}</ErrorNote> : null}
      {save.isSuccess && !save.isPending ? (
        <p className="mb-4 rounded-md border border-emerald-200 bg-emerald-50 px-4 py-2 text-sm text-emerald-800 dark:border-emerald-900 dark:bg-emerald-950/40 dark:text-emerald-300">
          Settings saved.
        </p>
      ) : null}

      <div className="grid gap-6 lg:grid-cols-[1fr_340px]">
        <div className="space-y-6">
          {/* --- Appearance ------------------------------------------- */}
          <Card>
            <CardHeader>
              <CardTitle>Appearance</CardTitle>
            </CardHeader>
            <CardContent>
              <AppearanceControls />
            </CardContent>
          </Card>

          {/* --- Model provider ---------------------------------------- */}
          <Card>
            <CardHeader>
              <CardTitle>Model provider</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="space-y-1.5">
                <label className="text-sm font-medium" htmlFor="provider">
                  Provider
                </label>
                <select
                  id="provider"
                  value={value("provider", current.provider)}
                  onChange={(event) => {
                    const chosen = findProvider(event.target.value);
                    setApiKey("");
                    setDraft((previous) => ({
                      ...previous,
                      provider: event.target.value,
                      ...(chosen?.baseUrl ? { base_url: chosen.baseUrl } : {}),
                    }));
                    setDiscovered([]);
                    setDiscoverNote("");
                  }}
                  className="h-9 w-full rounded-md border border-input bg-background px-3 py-1 text-sm"
                >
                  {PROVIDERS.map((item) => (
                    <option key={item.id} value={item.id}>
                      {item.label}
                    </option>
                  ))}
                </select>
                {provider ? (
                  <p className="text-xs text-muted-foreground">{provider.notes}</p>
                ) : null}
              </div>

              <div className="space-y-1.5">
                <label className="text-sm font-medium" htmlFor="base-url">
                  Base URL
                </label>
                <Input
                  id="base-url"
                  value={value("base_url", current.base_url)}
                  onChange={(event) => {
                    setApiKey("");
                    setDraft((previous) => ({ ...previous, base_url: event.target.value }));
                  }}
                  placeholder="http://127.0.0.1:9931/v1"
                />
                <p className="text-xs text-muted-foreground">
                  A desktop build can point this at 127.0.0.1 to reach a backend
                  on the same machine.
                </p>
              </div>

              <div className="space-y-1.5">
                <label className="text-sm font-medium" htmlFor="api-key">
                  API key
                </label>
                <Input
                  id="api-key"
                  type="password"
                  value={apiKey}
                  onChange={(event) => setApiKey(event.target.value)}
                  placeholder={
                    current.api_key_set && current.provider === value("provider", current.provider)
                      && current.base_url === value("base_url", current.base_url)
                      ? "•••••••• (saved, leave blank to keep)" : "not set"
                  }
                />
                <p className="text-xs text-muted-foreground">
                  {provider?.apiKeyNeeded === "yes"
                    ? "This provider requires a key."
                    : "Optional for local servers."}
                </p>
              </div>

              {/* --- Model id ------------------------------------------ */}
              <div className="space-y-1.5">
                <label className="text-sm font-medium" htmlFor="model-id">
                  Model id
                </label>
                <Input
                  id="model-id"
                  value={value("model", current.model)}
                  onChange={(event) =>
                    setDraft((previous) => ({
                      ...previous,
                      model: event.target.value,
                    }))
                  }
                  placeholder="Qwen3.6-35B-A3B-UD-Q3_K_XL"
                />
                <label className="flex items-center gap-2 text-xs text-muted-foreground">
                  <input
                    type="checkbox"
                    checked={modelOverride}
                    onChange={(event) => setModelOverride(event.target.checked)}
                  />
                  Use this id as-is, ignoring the provider's list
                </label>
              </div>

              {/* --- Retrieve and test --------------------------------- */}
              <div className="flex flex-wrap gap-2">
                <Button
                  variant="outline"
                  onClick={() => discover.mutate()}
                  disabled={discover.isPending || !canDiscover}
                  title={
                    canDiscover
                      ? "Ask the provider which models it has"
                      : "This provider does not publish a model list"
                  }
                >
                  {discover.isPending ? "Retrieving…" : "Retrieve models"}
                </Button>
                <Button
                  variant="outline"
                  onClick={() => test.mutate()}
                  disabled={test.isPending}
                >
                  {test.isPending ? "Testing…" : "Test connection"}
                </Button>
              </div>

              {discoverNote ? (
                <p className="text-xs text-muted-foreground">{discoverNote}</p>
              ) : null}

              {provider?.downloadHint ? (
                <p className="rounded-md bg-muted px-3 py-2 text-xs text-muted-foreground">
                  {provider.downloadHint}
                </p>
              ) : null}

              {discovered.length > 0 ? (
                <ul className="space-y-1.5">
                  {discovered.map((model) => (
                    <li
                      key={model.id}
                      className={cn(
                        "flex items-center justify-between gap-3 rounded-md border px-3 py-2 text-sm",
                        value("model", current.model) === model.id
                          ? "border-primary bg-primary/10"
                          : "border-border",
                      )}
                    >
                      <div className="min-w-0">
                        <p className="truncate">{model.id}</p>
                        {typeof model.details?.context === "number" ? (
                          <p className="text-xs text-muted-foreground">
                            {Math.round(model.details.context / 1024)}k context
                          </p>
                        ) : null}
                      </div>
                      <div className="flex shrink-0 items-center gap-2">
                        {model.loaded ? <StatusBadge status="ready" /> : null}
                        <Button
                          size="sm"
                          variant="secondary"
                          onClick={() =>
                            setDraft((previous) => ({ ...previous, model: model.id }))
                          }
                        >
                          Use
                        </Button>
                      </div>
                    </li>
                  ))}
                </ul>
              ) : null}
            </CardContent>
          </Card>

          {/* --- Document extraction ----------------------------------- */}
          <Card>
            <CardHeader>
              <CardTitle>Document extraction</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="space-y-1.5">
                <label className="text-sm font-medium" htmlFor="extractor">
                  Extractor
                </label>
                <select
                  id="extractor"
                  value={value("extractor", current.extractor)}
                  onChange={(event) =>
                    setDraft((previous) => ({
                      ...previous,
                      extractor: event.target.value,
                    }))
                  }
                  className="h-9 w-full rounded-md border border-input bg-background px-3 py-1 text-sm"
                >
                  {extractorOptions.map((option) => (
                    <option key={option.id} value={option.id}>
                      {option.label}
                    </option>
                  ))}
                </select>
                <p className="text-xs text-muted-foreground">
                  {extractor?.description ?? "Docling is the default."}{" "}
                  <span className="font-medium">
                    Currently: {current.extractor}
                  </span>
                </p>
              </div>

              {extractor?.needsModelPath && <>
              <FolderPicker
                id="model-path"
                label={`${extractor.label} model directory`}
                value={value(pathKey, current[pathKey] ?? "")}
                onChange={(path) =>
                  setDraft((previous) => ({
                    ...previous,
                    [pathKey]: path,
                  }))
                }
                placeholder="Leave empty to use the library's own cache"
                hint={extractor.id === "mineru"
                  ? "MinerU downloads models here on first use. This folder is separate from Docling’s."
                  : "Where Download models puts the weights, and where Docling looks for them."}
              />

              <div className="space-y-1.5">
                <label className="text-sm font-medium" htmlFor="device">
                  Inference runner
                </label>
                <select
                  id="device"
                  value={value("extractor_device", current.extractor_device === "vulkan" ? "auto" : current.extractor_device)}
                  onChange={(event) =>
                    setDraft((previous) => ({
                      ...previous,
                      extractor_device: event.target.value,
                    }))
                  }
                  className="h-9 w-full rounded-md border border-input bg-background px-3 py-1 text-sm"
                >
                  {runners.map((option) => (
                    <option key={option.id} value={option.id}>
                      {option.label}
                    </option>
                  ))}
                </select>
                <p className="text-xs text-muted-foreground">
                  {runners.find((option) => option.id === value("extractor_device", current.extractor_device))
                    ?.description}
                </p>
              </div>

              </>}
              {extractor?.id === "docling" && <label className="flex items-start gap-3">
                <input
                  type="checkbox"
                  className="mt-1"
                  checked={value(
                    "formula_enrichment",
                    current.formula_enrichment ?? false,
                  )}
                  onChange={(event) =>
                    setDraft((previous) => ({
                      ...previous,
                      formula_enrichment: event.target.checked,
                    }))
                  }
                />
                <span>
                  <span className="text-sm font-medium">Read formulas</span>
                  <span className="block text-xs text-muted-foreground">
                    Uses docling's formula model so equations arrive as LaTeX
                    and are typeset. Slower, and it downloads one more model
                    (about 200 MB) on the next parse. Applies to documents
                    parsed from now on.
                  </span>
                </span>
              </label>}

              {devices ? (
                <div className="rounded-md border border-border bg-muted/40 px-3 py-2 text-xs">
                  <p className="font-medium">This machine</p>
                  <ul className="mt-1 space-y-0.5 text-muted-foreground">
                    <li>
                      Docling runners:{" "}
                      {devices.available.join(", ") || "none detected"}
                    </li>
                    <li>
                      CUDA:{" "}
                      {devices.cuda_available
                        ? `yes — ${devices.cuda_devices.join(", ") || "device present"}`
                        : "no"}
                    </li>
                    {extractor?.id === "docling" && !devices.cuda_available && capabilities.data?.cuda_note ? (
                      <li className="text-muted-foreground/80">
                        {capabilities.data.cuda_note}
                      </li>
                    ) : null}
                    {capabilities.data?.gpus ? (
                      <li>
                        Graphics:{" "}
                        {capabilities.data.gpus.names.join(", ") ||
                          "none identified"}
                        {capabilities.data.gpus.driver
                          ? ` · NVIDIA driver ${capabilities.data.gpus.driver}`
                          : ""}
                      </li>
                    ) : null}
                    <li>
                      MinerU:{" "}
                      {capabilities.data?.mineru_available ? "available" : "see setup below"}
                    </li>

                  </ul>
                </div>
              ) : null}

              {extractor?.id === "mineru" ? (
                <div className="space-y-1.5">
                  <label className="text-sm font-medium" htmlFor="mineru-tier">
                    MinerU tier
                  </label>
                  <select
                    id="mineru-tier"
                    value={value("mineru_tier", current.mineru_tier)}
                    onChange={(event) =>
                      setDraft((previous) => ({
                        ...previous,
                        mineru_tier: event.target.value,
                      }))
                    }
                    className="h-9 w-full rounded-md border border-input bg-background px-3 py-1 text-sm"
                  >
                    {MINERU_TIERS.map((option) => (
                      <option key={option.id} value={option.id}>
                        {option.label}
                      </option>
                    ))}
                  </select>
                </div>
              ) : null}

              {/* Where the models are, and how to get them. */}
              <div className="space-y-2 border-t border-border pt-4">
                <p className="text-sm font-medium">Models</p>
                {(capabilities.data?.extractor_info ?? []).map((info) => (
                  <div
                    key={info.extractor}
                    className="rounded-md border border-border px-3 py-2 text-xs"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-medium">{info.label}</span>
                      <span
                        className={
                          info.models_present
                            ? "text-emerald-700 dark:text-emerald-400"
                            : "text-amber-700 dark:text-amber-400"
                        }
                      >
                        {info.models_present
                          ? "Model files found"
                          : info.installed
                            ? "Not downloaded"
                            : "Not installed"}
                      </span>
                    </div>
                    <p className="mt-1 break-all text-muted-foreground">
                      {info.model_path || info.cache_dir}
                    </p>
                    {info.detail ? (
                      <p className="mt-1 break-words text-muted-foreground">{info.detail}</p>
                    ) : null}
                    {info.extractor === "mineru" && (
                      <div className="mt-3"><MineruSetup installed={info.installed} /></div>
                    )}
                    <div className="mt-1.5 flex flex-wrap items-center gap-2">
                      {!info.models_present && info.extractor === "docling" ? (
                        <Button
                          size="sm"
                          variant="outline"
                          onClick={() => downloadModels.mutate(info.extractor)}
                          disabled={downloadModels.isPending}
                        >
                          {downloadModels.isPending &&
                          downloadModels.variables === info.extractor
                            ? "Downloading…"
                            : "Download models"}
                        </Button>
                      ) : null}
                      <a
                        href={info.homepage}
                        target="_blank"
                        rel="noreferrer"
                        className="text-primary underline underline-offset-2"
                      >
                        Install guide
                      </a>
                      <a
                        href={info.models_page}
                        target="_blank"
                        rel="noreferrer"
                        className="text-primary underline underline-offset-2"
                      >
                        Model weights
                      </a>
                    </div>
                    {info.extractor === "mineru" && <p className="mt-1 text-muted-foreground">Managed version: {info.install.split("==").pop()}</p>}
                  </div>
                ))}
                {downloadModels.isSuccess ? (
                  <p className="text-emerald-700 dark:text-emerald-400">{downloadModels.data.detail}</p>
                ) : null}
                {downloadModels.isError ? (
                  <p className="text-red-600 dark:text-red-400">
                    {(downloadModels.error as Error).message}
                  </p>
                ) : null}
                <p className="text-xs text-muted-foreground">
                  Select an extractor above to change its model directory.
                </p>
              </div>
            </CardContent>
          </Card>

          {/* --- Extraction libraries ---------------------------------- */}
          <RuntimeLibraries />

          {/* --- Storage ----------------------------------------------- */}
          <Card>
            <CardHeader>
              <CardTitle>Storage</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <FolderPicker
                id="projects-dir"
                label="Project folder"
                value={value("projects_dir", current.projects_dir)}
                onChange={(path) =>
                  setDraft((previous) => ({ ...previous, projects_dir: path }))
                }
                placeholder="Leave empty to use the storage volume"
                hint="Each project gets a folder with the original document, the extracted text and the images."
              />

              <FolderPicker
                id="documents-dir"
                label="Documents folder"
                value={value("documents_dir", current.documents_dir)}
                onChange={(path) =>
                  setDraft((previous) => ({ ...previous, documents_dir: path }))
                }
                placeholder="Leave empty to keep documents with their project"
              />
            </CardContent>
          </Card>

          {/* --- The dialogue ----------------------------------------- */}
          <Card>
            <CardHeader>
              <CardTitle>Dialogue</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="space-y-1.5">
                <label className="text-sm font-medium" htmlFor="socratic-language">
                  Language of the questions
                </label>
                <select
                  id="socratic-language"
                  value={value("socratic_language", current.socratic_language)}
                  onChange={(event) =>
                    setDraft((previous) => ({
                      ...previous,
                      socratic_language: event.target.value,
                    }))
                  }
                  className="h-9 w-full rounded-md border border-input bg-background px-3 py-1 text-sm"
                >
                  {LANGUAGES.map((option) => (
                    <option key={option.id} value={option.id}>
                      {option.label}
                    </option>
                  ))}
                </select>
                <p className="text-xs text-muted-foreground">
                  The document is read as it is; this is only the language the
                  questions and the closing remarks come back in. Save the
                  settings to apply it.
                </p>
              </div>
              <label className="block text-sm font-medium" htmlFor="context-chars">
                Reading material per turn
              </label>
              <select id="context-chars" className="h-9 w-full rounded-md border bg-background px-3 text-sm"
                value={value("context_chars", current.context_chars ?? 4200)}
                onChange={event => setDraft(previous => ({ ...previous, context_chars: Number(event.target.value) }))}>
                <option value={2000}>Economy · 2,000 characters</option>
                <option value={4200}>Balanced · 4,200 characters</option>
                <option value={12000}>Detailed · 12,000 characters</option>
                {current.context_chars && ![2000, 4200, 12000].includes(current.context_chars) && (
                  <option value={current.context_chars}>Custom · {current.context_chars} characters</option>
                )}
              </select>
              <p className="text-xs text-muted-foreground">
                A smaller limit uses fewer input tokens but may omit details. This caps source excerpts, not your answer or the tutor’s instructions.
              </p>
            </CardContent>
          </Card>

          {/* --- Retrieval and local model ---------------------------- */}
          <Card>
            <CardHeader>
              <CardTitle>Retrieval</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <label className="flex items-start gap-3">
                <input
                  type="checkbox"
                  className="mt-1 h-4 w-4"
                  checked={value("vector_search_enabled", current.vector_search_enabled)}
                  onChange={(event) =>
                    setDraft((previous) => ({
                      ...previous,
                      vector_search_enabled: event.target.checked,
                    }))
                  }
                />
                <span>
                  <span className="text-sm font-medium">Vector search</span>
                  <span className="block text-xs text-muted-foreground">
                    Index every chapter with Chroma and retrieve the passages
                    relevant to each answer, instead of truncating the chapter.
                  </span>
                </span>
              </label>

              <div className="space-y-1.5">
                <label className="text-sm font-medium" htmlFor="top-k">
                  Passages per turn
                </label>
                <Input
                  id="top-k"
                  type="number"
                  min={1}
                  max={32}
                  value={value("retrieval_top_k", current.retrieval_top_k)}
                  onChange={(event) =>
                    setDraft((previous) => ({
                      ...previous,
                      retrieval_top_k: Number(event.target.value),
                    }))
                  }
                />
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Local model</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <label className="flex items-start gap-3">
                <input
                  type="checkbox"
                  className="mt-1 h-4 w-4"
                  checked={value("auto_unload", current.auto_unload)}
                  onChange={(event) =>
                    setDraft((previous) => ({
                      ...previous,
                      auto_unload: event.target.checked,
                    }))
                  }
                />
                <span>
                  <span className="text-sm font-medium">Unload when idle</span>
                  <span className="block text-xs text-muted-foreground">
                    Release the GPU after a dialogue finishes. Only applies to
                    local providers.
                  </span>
                </span>
              </label>

              <div className="space-y-1.5">
                <label className="text-sm font-medium" htmlFor="unload-after">
                  Unload after (seconds)
                </label>
                <Input
                  id="unload-after"
                  type="number"
                  min={0}
                  max={3600}
                  value={value("unload_after_seconds", current.unload_after_seconds)}
                  onChange={(event) =>
                    setDraft((previous) => ({
                      ...previous,
                      unload_after_seconds: Number(event.target.value),
                    }))
                  }
                />
              </div>

              <div className="space-y-2">
                <p className="text-sm font-medium">Loaded models</p>
                {localModels.data && localModels.data.data.length > 0 ? (
                  <ul className="space-y-1">
                    {localModels.data.data.map((model) => (
                      <li
                        key={model.id}
                        className="flex items-center justify-between gap-2 rounded-md border border-border px-3 py-2 text-sm"
                      >
                        <span className="truncate" title={model.id}>
                          {model.id}
                        </span>
                        <StatusBadge
                          status={model.sleeping ? "sleeping" : "ready"}
                        />
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="text-xs text-muted-foreground">
                    No local model is loaded right now.
                  </p>
                )}
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => unload.mutate()}
                  disabled={unload.isPending}
                >
                  {unload.isPending ? "Unloading…" : "Unload now"}
                </Button>
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Keyboard shortcuts</CardTitle>
            </CardHeader>
            <CardContent>
              <table className="w-full text-sm">
                <tbody>
                  {SHORTCUT_ROWS.map(([keys, description]) => (
                    <tr key={keys}>
                      <td className="w-24 py-1 pr-4 align-top">
                        {keys.split("+").map((part) => (
                          <kbd key={part} className="mr-1">
                            {part.toUpperCase()}
                          </kbd>
                        ))}
                      </td>
                      <td className="py-1 text-muted-foreground">{description}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <p className="mt-3 text-xs text-muted-foreground">
                Shortcuts are ignored while you are typing in a field. Press{" "}
                <kbd>?</kbd> anywhere to see this list.
              </p>
            </CardContent>
          </Card>
        </div>

        <Card className="h-fit lg:sticky lg:top-8">
          <CardHeader>
            <CardTitle>Backend</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4 text-sm">
            <div className="space-y-1.5">
              <label className="text-sm font-medium" htmlFor="backend-url">
                Backend address
              </label>
              <Input
                id="backend-url"
                value={backendUrl}
                onChange={(event) => setBackendUrl(event.target.value)}
                placeholder="Same origin (leave empty)"
              />
              <p className="text-xs text-muted-foreground">
                A desktop build points this at 127.0.0.1 to reach a backend on
                the same machine.
              </p>
              <div className="flex gap-2">
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => {
                    setBackendUrl(backendUrl);
                    setBackendNote("Saved. The next request uses this address.");
                  }}
                >
                  Use this address
                </Button>
                <Button
                  size="sm"
                  variant="ghost"
                  onClick={() => {
                    resetBackendUrl();
                    setBackendUrl("");
                    setBackendNote("Back to the same origin.");
                  }}
                >
                  Reset
                </Button>
              </div>
              {backendNote ? (
                <p className="text-xs text-muted-foreground">{backendNote}</p>
              ) : null}
            </div>

            <div>
              <p className="text-xs text-muted-foreground">Reported by the backend</p>
              <p className="font-mono text-xs">
                {capabilities.data?.backend_url ?? "—"}
              </p>
            </div>
            <div>
              <p className="text-xs text-muted-foreground">Backend version</p>
              <p className="font-mono text-xs">
                {capabilities.data?.api_version == null
                  ? "unknown — older than this app"
                  : `API v${capabilities.data.api_version}`}
              </p>
              {capabilities.data?.api_version != null &&
              capabilities.data.api_version < BACKEND_API_VERSION ? (
                <p className="text-xs text-amber-600 dark:text-amber-400">
                  This backend is older than the app. Rebuild the backend
                  binary and install again, or some settings will answer “Not
                  Found”.
                </p>
              ) : null}
            </div>
            <div>
              <p className="text-xs text-muted-foreground">Storage</p>
              <p className="break-all font-mono text-xs">
                {capabilities.data?.storage_dir ?? "—"}
              </p>
            </div>

            {isDesktop() ? (
              <div className="space-y-2 border-t border-border pt-4">
                <div className="flex items-center justify-between gap-2">
                  <p className="text-sm font-medium">Backend process</p>
                  <span
                    className={cn(
                      "rounded-full px-2 py-0.5 text-xs",
                      desktopBackend.data?.ready
                        ? "bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300"
                        : "bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300",
                    )}
                  >
                    {desktopBackend.data?.ready ? "Running" : "Not running"}
                  </span>
                </div>

                {desktopBackend.data?.problem ? (
                  <ErrorNote>{desktopBackend.data.problem}</ErrorNote>
                ) : null}

                <div>
                  <p className="text-xs text-muted-foreground">Data folder</p>
                  <p className="break-all font-mono text-xs">
                    {desktopBackend.data?.data_dir ?? "—"}
                  </p>
                </div>
                <div>
                  <p className="text-xs text-muted-foreground">Log</p>
                  <p className="break-all font-mono text-xs">
                    {desktopBackend.data?.log_path ?? "—"}
                  </p>
                </div>

                {desktopBackend.data?.log_tail ? (
                  <details className="rounded-md border border-border bg-muted/40 p-2">
                    <summary className="cursor-pointer text-xs font-medium">
                      What the backend printed
                    </summary>
                    <pre className="mt-2 max-h-56 overflow-auto whitespace-pre-wrap break-all font-mono text-[11px]">
                      {desktopBackend.data.log_tail}
                    </pre>
                  </details>
                ) : null}

                <Button
                  size="sm"
                  variant="outline"
                  disabled={restartBackend.isPending}
                  onClick={() => restartBackend.mutate()}
                >
                  Start the backend again
                </Button>
              </div>
            ) : null}
          </CardContent>
        </Card>
      </div>
    </Layout>
  );
}
