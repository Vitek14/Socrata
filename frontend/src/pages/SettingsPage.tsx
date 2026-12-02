import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/api/client";
import type { CatalogueModel, SettingsUpdate } from "@/api/types";
import { Layout, ErrorNote, Spinner, StatusBadge } from "@/components/Layout";
import { AppearanceControls } from "@/components/AppearanceControls";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { SHORTCUT_ROWS } from "@/hooks/useShortcuts";
import { cn } from "@/lib/utils";

const PROVIDER_ORDER = ["local", "ollama", "openrouter", "custom"];

export function SettingsPage() {
  const queryClient = useQueryClient();

  const settings = useQuery({ queryKey: ["settings"], queryFn: api.getSettings });
  const catalogue = useQuery({
    queryKey: ["catalogue"],
    queryFn: api.getModelCatalogue,
  });
  const localModels = useQuery({
    queryKey: ["local-models"],
    queryFn: api.getLocalModels,
    refetchInterval: 10000,
  });

  const [draft, setDraft] = useState<SettingsUpdate>({});
  const [apiKey, setApiKey] = useState("");
  const [filter, setFilter] = useState("");

  useEffect(() => {
    if (settings.data) setDraft({});
  }, [settings.data]);

  const save = useMutation({
    mutationFn: () =>
      api.updateSettings({
        ...draft,
        ...(apiKey ? { api_key: apiKey } : {}),
      }),
    onSuccess: async () => {
      setDraft({});
      setApiKey("");
      await queryClient.invalidateQueries({ queryKey: ["settings"] });
    },
  });

  const applyCatalogue = useMutation({
    mutationFn: (modelId: string) => api.applyCatalogueModel(modelId),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["settings"] });
    },
  });

  const unload = useMutation({
    mutationFn: () => api.unloadLocalModel(),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["local-models"] });
    },
  });

  const value = <K extends keyof SettingsUpdate>(
    key: K,
    fallback: NonNullable<SettingsUpdate[K]>,
  ): NonNullable<SettingsUpdate[K]> =>
    draft[key] !== undefined ? (draft[key] as NonNullable<SettingsUpdate[K]>) : fallback;

  const providers = catalogue.data?.providers ?? {};
  const models = useMemo(() => {
    const all = catalogue.data?.models ?? [];
    const needle = filter.trim().toLowerCase();
    if (!needle) return all;
    return all.filter((model) =>
      [model.name, model.family, model.provider, model.parameters]
        .join(" ")
        .toLowerCase()
        .includes(needle),
    );
  }, [catalogue.data, filter]);

  const grouped = useMemo(() => {
    const groups = new Map<string, CatalogueModel[]>();
    for (const model of models) {
      const bucket = groups.get(model.provider) ?? [];
      bucket.push(model);
      groups.set(model.provider, bucket);
    }
    return PROVIDER_ORDER.filter((p) => groups.has(p)).map((provider) => [
      provider,
      groups.get(provider)!,
    ] as const);
  }, [models]);

  if (settings.isLoading || catalogue.isLoading) {
    return (
      <Layout title="Settings">
        <Spinner label="Loading settings…" />
      </Layout>
    );
  }

  if (settings.isError || !settings.data) {
    return (
      <Layout title="Settings" back={{ to: "/", label: "All projects" }}>
        <ErrorNote>{(settings.error as Error)?.message ?? "Could not load settings"}</ErrorNote>
      </Layout>
    );
  }

  const current = settings.data;

  return (
    <Layout
      title="Settings"
      back={{ to: "/", label: "All projects" }}
      subtitle="Choose the model that questions you, and how Socrata retrieves context."
      actions={
        <Button
          onClick={() => save.mutate()}
          disabled={save.isPending || (Object.keys(draft).length === 0 && !apiKey)}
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
          <Card>
            <CardHeader>
              <CardTitle>Appearance</CardTitle>
            </CardHeader>
            <CardContent>
              <AppearanceControls />
            </CardContent>
          </Card>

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
                    const provider = event.target.value;
                    const preset = providers[provider];
                    setDraft((previous) => ({
                      ...previous,
                      provider,
                      ...(preset?.base_url ? { base_url: preset.base_url } : {}),
                    }));
                  }}
                  className="h-9 w-full rounded-md border border-input bg-background px-3 py-1 text-sm"
                >
                  {PROVIDER_ORDER.filter((p) => providers[p]).map((provider) => (
                    <option key={provider} value={provider}>
                      {providers[provider].label}
                    </option>
                  ))}
                </select>
                {providers[value("provider", current.provider)]?.notes ? (
                  <p className="text-xs text-muted-foreground">
                    {providers[value("provider", current.provider)].notes}
                  </p>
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
                    setDraft((previous) => ({ ...previous, base_url: event.target.value }))
                  }
                  placeholder="http://host.docker.internal:8080/v1"
                />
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
                  {providers[value("provider", current.provider)]?.api_key_needed ===
                  "yes"
                    ? "This provider requires a key."
                    : "Optional for local servers."}
                </p>
              </div>

              <div className="space-y-1.5">
                <label className="text-sm font-medium" htmlFor="model-id">
                  Model id
                </label>
                <Input
                  id="model-id"
                  value={value("model", current.model)}
                  onChange={(event) =>
                    setDraft((previous) => ({ ...previous, model: event.target.value }))
                  }
                  placeholder="local-model"
                />
                <p className="text-xs text-muted-foreground">
                  Sent verbatim to the provider. For llama.cpp this is only a label.
                </p>
              </div>
            </CardContent>
          </Card>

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
                <p className="text-xs text-muted-foreground">
                  More passages mean better coverage but a longer prompt.
                </p>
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
                          status={
                            model.sleeping
                              ? "sleeping"
                              : model.processing
                                ? "parsing"
                                : "ready"
                          }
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
                {unload.isError ? (
                  <p className="text-xs text-amber-700">
                    {(unload.error as Error).message}
                  </p>
                ) : null}
                {unload.isSuccess ? (
                  <p className="text-xs text-emerald-700">{unload.data.detail}</p>
                ) : null}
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
            <CardTitle>Model catalogue</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            <Input
              value={filter}
              onChange={(event) => setFilter(event.target.value)}
              placeholder="Search models…"
            />
            <div className="max-h-[32rem] space-y-4 overflow-y-auto pr-1">
              {grouped.map(([provider, entries]) => (
                <div key={provider}>
                  <p className="mb-1.5 text-xs font-medium uppercase tracking-wide text-muted-foreground">
                    {providers[provider]?.label ?? provider}
                  </p>
                  <ul className="space-y-2">
                    {entries.map((model) => (
                      <li
                        key={model.id}
                        className={cn(
                          "rounded-md border px-3 py-2",
                          current.model_id === model.id
                            ? "border-primary bg-primary/5"
                            : "border-border",
                        )}
                      >
                        <div className="flex items-start justify-between gap-2">
                          <div className="min-w-0">
                            <p className="truncate text-sm font-medium">{model.name}</p>
                            <p className="text-xs text-muted-foreground">
                              {model.parameters} · {model.size_hint} · {model.context_hint}
                            </p>
                          </div>
                          <Button
                            size="sm"
                            variant={current.model_id === model.id ? "secondary" : "outline"}
                            onClick={() => applyCatalogue.mutate(model.id)}
                            disabled={applyCatalogue.isPending}
                          >
                            {current.model_id === model.id ? "Selected" : "Use"}
                          </Button>
                        </div>
                        {model.notes ? (
                          <p className="mt-1 text-xs text-muted-foreground">{model.notes}</p>
                        ) : null}
                        {model.download_url ? (
                          <a
                            href={model.download_url}
                            target="_blank"
                            rel="noreferrer"
                            className="mt-1 inline-block text-xs text-primary underline"
                          >
                            Download / model page
                          </a>
                        ) : null}
                        {model.download_command ? (
                          <pre className="mt-1.5 overflow-x-auto rounded bg-muted px-2 py-1 text-[11px]">
                            {model.download_command}
                          </pre>
                        ) : null}
                      </li>
                    ))}
                  </ul>
                </div>
              ))}
            </div>
          </CardContent>
        </Card>
      </div>
    </Layout>
  );
}
