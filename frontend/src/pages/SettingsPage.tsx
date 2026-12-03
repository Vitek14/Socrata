import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/api/client";
import type { SettingsUpdate } from "@/api/types";
import { Layout, ErrorNote, Spinner, StatusBadge } from "@/components/Layout";
import { AppearanceControls } from "@/components/AppearanceControls";
import { FolderPicker } from "@/components/FolderPicker";
import { RuntimeLibraries } from "@/components/RuntimeLibraries";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { SHORTCUT_ROWS } from "@/hooks/useShortcuts";
import { useBackendStore } from "@/stores/backend";
import { cn } from "@/lib/utils";
import {
  DEVICES,
  EXTRACTORS,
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
      setDraft({});
      setApiKey("");
      setModelOverride(settings.data.model_override);
    }
  }, [settings.data]);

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
      await queryClient.invalidateQueries({ queryKey: ["settings"] });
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
    mutationFn: (extractor: string) =>
      api.downloadExtractorModels(
        extractor,
        draft.extractor_model_path ??
          settings.data?.extractor_model_path ??
          "",
      ),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["capabilities"] });
    },
  });

  const value = <K extends keyof SettingsUpdate>(
    key: K,
    fallback: NonNullable<SettingsUpdate[K]>,
  ): NonNullable<SettingsUpdate[K]> =>
    draft[key] !== undefined ? (draft[key] as NonNullable<SettingsUpdate[K]>) : fallback;

  const current = settings.data;
  const provider = findProvider(value("provider", current?.provider ?? "llamacpp"));
  const extractor = findExtractor(value("extractor", current?.extractor ?? "docling"));
  const devices = capabilities.data?.devices;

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
      actions={
        <Button
          onClick={() => save.mutate()}
          disabled={save.isPending || !dirty}
        >
          {save.isPending ? "Saving…" : "Save changes"}
        </Button>
      }
    >
      {save.isError ? <ErrorNote>{(save.error as Error).message}</ErrorNote> : null}
      {save.isSuccess && !save.isPending ? (
        <p className="mb-4 rounded-md border border-emerald-200 bg-emerald-50 px-4 py-2 text-sm text-emerald-800">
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
                  onChange={(event) =>
                    setDraft((previous) => ({
                      ...previous,
                      base_url: event.target.value,
                    }))
                  }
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
                    current.api_key_set ? "•••••••• (saved, leave blank to keep)" : "not set"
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
                  {extractor?.description ??
                    "Docling is the default."}{" "}
                  <span className="font-medium">
                    Currently: {current.extractor}
                  </span>
                </p>
              </div>

              <div className="space-y-1.5">
                <label className="text-sm font-medium" htmlFor="model-path">
                  Model directory
                </label>
                <Input
                  id="model-path"
                  value={value("extractor_model_path", current.extractor_model_path)}
                  onChange={(event) =>
                    setDraft((previous) => ({
                      ...previous,
                      extractor_model_path: event.target.value,
                    }))
                  }
                  placeholder="Leave empty to use the library's own cache"
                />
                <p className="text-xs text-muted-foreground">
                  Point this at a folder of already-downloaded weights to use
                  them instead of fetching them again.
                </p>
              </div>

              <div className="space-y-1.5">
                <label className="text-sm font-medium" htmlFor="device">
                  Inference runner
                </label>
                <select
                  id="device"
                  value={value("extractor_device", current.extractor_device)}
                  onChange={(event) =>
                    setDraft((previous) => ({
                      ...previous,
                      extractor_device: event.target.value,
                    }))
                  }
                  className="h-9 w-full rounded-md border border-input bg-background px-3 py-1 text-sm"
                >
                  {DEVICES.map((option) => (
                    <option key={option.id} value={option.id}>
                      {option.label}
                    </option>
                  ))}
                </select>
                <p className="text-xs text-muted-foreground">
                  {DEVICES.find((option) => option.id === value("extractor_device", current.extractor_device))
                    ?.description}
                </p>
              </div>

              {devices ? (
                <div className="rounded-md border border-border bg-muted/40 px-3 py-2 text-xs">
                  <p className="font-medium">This machine</p>
                  <ul className="mt-1 space-y-0.5 text-muted-foreground">
                    <li>
                      Available runners:{" "}
                      {devices.available.join(", ") || "none detected"}
                    </li>
                    <li>
                      CUDA:{" "}
                      {devices.cuda_available
                        ? `yes — ${devices.cuda_devices.join(", ") || "device present"}`
                        : "no"}
                    </li>
                    <li>Vulkan: {devices.vulkan_available ? "yes" : "no"}</li>
                    <li>
                      MinerU:{" "}
                      {capabilities.data?.mineru_available
                        ? "available"
                        : "not reachable from here"}
                    </li>
                    {capabilities.data?.mineru_detail ? (
                      <li className="text-muted-foreground/80">
                        {capabilities.data.mineru_detail}
                      </li>
                    ) : null}
                  </ul>
                </div>
              ) : null}

              {current.extractor === "mineru" ? (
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
                            ? "text-emerald-700"
                            : "text-amber-700"
                        }
                      >
                        {info.models_present
                          ? "Models ready"
                          : info.installed
                            ? "Not downloaded"
                            : "Not installed"}
                      </span>
                    </div>
                    <p className="mt-1 break-all text-muted-foreground">
                      {info.model_path || info.cache_dir}
                    </p>
                    {info.detail ? (
                      <p className="mt-1 text-muted-foreground">{info.detail}</p>
                    ) : null}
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
                    <p className="mt-1 text-muted-foreground">
                      <code className="font-mono">{info.install}</code>
                    </p>
                  </div>
                ))}
                {downloadModels.isSuccess ? (
                  <p className="text-emerald-700">{downloadModels.data.detail}</p>
                ) : null}
                {downloadModels.isError ? (
                  <p className="text-red-600">
                    {(downloadModels.error as Error).message}
                  </p>
                ) : null}
                <p className="text-muted-foreground">
                  Use <strong>Model directory</strong> above to point an
                  extractor at models you already have.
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
              <p className="text-xs text-muted-foreground">Storage</p>
              <p className="break-all font-mono text-xs">
                {capabilities.data?.storage_dir ?? "—"}
              </p>
            </div>
          </CardContent>
        </Card>
      </div>
    </Layout>
  );
}
