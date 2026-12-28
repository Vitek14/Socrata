import { useMemo, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router-dom";
import { api } from "@/api/client";
import { Dropzone, isPdf, type DroppedFile } from "@/components/Dropzone";
import { Layout, StatusBadge, ErrorNote, Spinner } from "@/components/Layout";
import { RuntimeNotice } from "@/components/RuntimeNotice";
import { MineruSetup } from "@/components/MineruSetup";
import { LlmNotice } from "@/components/LlmNotice";
import { TopicForm } from "@/components/TopicForm";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { useShortcuts } from "@/hooks/useShortcuts";
import { useDropTarget } from "@/lib/useDropTarget";
import { devicesFor, EXTRACTORS, MINERU_TIERS } from "./providerPresets";

interface PendingUpload {
  file: File;
  title: string;
  extractor: string;
  device: string;
  modelPath: string;
  mineruTier: string;
}

export function LibraryPage() {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const fileInput = useRef<HTMLInputElement>(null);
  const [title, setTitle] = useState("");
  const [topicMode, setTopicMode] = useState(false);
  const [extractor, setExtractor] = useState("");
  const [tier, setTier] = useState("");
  const [deleting, setDeleting] = useState<number | null>(null);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [advanced, setAdvanced] = useState(false);
  const [pending, setPending] = useState<PendingUpload | null>(null);

  const capabilities = useQuery({
    queryKey: ["capabilities"],
    queryFn: api.getCapabilities,
  });

  const projects = useQuery({
    queryKey: ["projects"],
    queryFn: api.listProjects,
    refetchInterval: (query) => {
      const data = query.state.data as { status: string }[] | undefined;
      return data?.some((p) => p.status === "parsing") ? 2000 : false;
    },
  });

  const upload = useMutation({
    mutationFn: (payload: {
      file: File;
      title: string;
      extractor?: string;
      device?: string;
      modelPath?: string;
      mineruTier?: string;
    }) =>
      api.uploadProject(payload.file, payload.title || undefined, {
        extractor: payload.extractor,
        device: payload.device,
        modelPath: payload.modelPath,
        mineruTier: payload.mineruTier,
      }),
    onSuccess: async () => {
      setSelectedFile(null);
      setTitle("");
      setAdvanced(false);
      setPending(null);
      if (fileInput.current) fileInput.current.value = "";
      await queryClient.invalidateQueries({ queryKey: ["projects"] });
    },
  });

  const remove = useMutation({
    mutationFn: (id: number) => api.deleteProject(id),
    onSuccess: async (_, id) => {
      setDeleting(null);
      // SQLite can reuse IDs after the last project or session is removed.
      // Never restore another project's transcript from the in-memory cache.
      queryClient.removeQueries({ queryKey: ["project", id] });
      queryClient.removeQueries({ queryKey: ["project-gaps", id] });
      for (const key of ["session", "session-context", "messages", "progress"]) {
        queryClient.removeQueries({ queryKey: [key], type: "inactive" });
      }
      await queryClient.invalidateQueries({ queryKey: ["projects"] });
    },
  });

  useShortcuts(
    useMemo(
      () => [
        {
          keys: "n",
          description: "Focus the file picker",
          action: () => {
            fileInput.current?.focus();
            // The input keeps focus afterwards, which would block every
            // other shortcut, so give it back to the page.
            fileInput.current?.blur();
          },
        },
      ],
      [],
    ),
  );

  const engine = extractor || capabilities.data?.default_extractor || "docling";
  const modelPathFor = (id: string) =>
    capabilities.data?.extractor_info?.find(info => info.extractor === id)?.model_path ?? "";
  const needsMineru = (id: string) => id === "mineru" && !capabilities.data?.mineru_available;

  const handleDrop = (dropped: DroppedFile) => {
    setTopicMode(false);
    setSelectedFile(dropped.file);
    setTitle(dropped.file.name.replace(/\.pdf$/i, ""));
    setAdvanced(dropped.advanced);
    if (dropped.advanced) {
      setPending({
        file: dropped.file,
        title: dropped.file.name.replace(/\.pdf$/i, ""),
        extractor: engine,
        device: capabilities.data?.extractor_device === "vulkan" ? "auto" : capabilities.data?.extractor_device || "auto",
        modelPath: modelPathFor(engine),
        mineruTier: tier || capabilities.data?.mineru_tier || "flash",
      });
    }
  };

  // A dropped PDF is taken anywhere on the page: aiming at the small box is
  // a game nobody should have to play.
  const { over, handlers } = useDropTarget({
    onFile: (file, advanced) => handleDrop({ file, advanced }),
    // The Linux webview reports the drop but not the file; opening the
    // picker is the only way to get the document, and it is what the user
    // was about to do anyway.
    onEmpty: () => fileInput.current?.click(),
    accepts: isPdf,
    disabled: upload.isPending,
  });

  const confirmAdvanced = () => {
    if (!pending) return;
    upload.mutate({
      file: pending.file,
      title: pending.title,
      extractor: pending.extractor,
      device: pending.device,
      modelPath: pending.modelPath,
      mineruTier: pending.mineruTier,
    });
  };

  const devices = capabilities.data?.devices;

  return (
    <div {...handlers} className="relative min-h-screen">
      <Layout
        title="Socrata"
        subtitle="Study a PDF or learn a topic from scratch. Read, practice and review at your own pace."
        actions={
          <>
            <Button variant="outline" onClick={() => navigate("/progress")}>
              Progress
            </Button>
            <Button variant="outline" onClick={() => navigate("/settings")}>
              Settings
            </Button>
          </>
        }
      >
        <LlmNotice />
        {!topicMode && engine === "docling" && <RuntimeNotice />}

        <div className="grid gap-6 lg:grid-cols-[1fr_380px]">
          <div className="min-w-0 space-y-3">
            {remove.isError && <ErrorNote>{remove.error.message}</ErrorNote>}
            {projects.isLoading ? (
              <Spinner label="Loading projects…" />
            ) : projects.isError ? (
              <ErrorNote>
                Could not load projects: {(projects.error as Error).message}
              </ErrorNote>
            ) : projects.data && projects.data.length > 0 ? (
              projects.data.map((project) => (
                <Card key={project.id}>
                  <CardHeader className="flex-row flex-wrap items-center justify-between gap-3 pb-3">
                    <div className="min-w-0 break-words">
                      <CardTitle>
                        <Link
                          to={`/projects/${project.id}`}
                          className="hover:underline"
                        >
                          {project.title}
                        </Link>
                      </CardTitle>
                      <p className="mt-1 text-xs text-muted-foreground">
                        {project.source_kind === "topic" ? "AI topic course" : `${project.source_filename} · ${project.page_count} pages`}
                      </p>
                    </div>
                    <div className="flex items-center gap-2">
                      <StatusBadge status={project.status} />
                      <Button
                        variant="ghost"
                        size="sm"
                        onClick={() => deleting === project.id ? remove.mutate(project.id) : setDeleting(project.id)}
                        disabled={remove.isPending}
                      >
                        {deleting === project.id ? "Confirm delete" : "Delete"}
                      </Button>
                      {deleting === project.id && <Button size="sm" variant="outline" onClick={() => setDeleting(null)}>Cancel</Button>}
                    </div>
                  </CardHeader>
                  {project.error ? (
                    <CardContent>
                      <ErrorNote>{project.error}</ErrorNote>
                    </CardContent>
                  ) : null}
                </Card>
              ))
            ) : (
              <Card>
                <CardContent className="py-10 text-center text-sm text-muted-foreground">
                  No projects yet. Start with a PDF or describe a topic you want to learn.
                </CardContent>
              </Card>
            )}
          </div>

          <Card className="h-fit">
            <CardHeader>
              <CardTitle>New project</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="flex gap-1 rounded-lg bg-muted p-1">
                {([[false, "Upload PDF"], [true, "Learn a topic"]] as const).map(([isTopic, label]) => (
                  <button type="button" key={String(label)} aria-pressed={topicMode === isTopic}
                    className="flex-1 rounded-md py-2 text-sm font-medium text-muted-foreground aria-pressed:bg-card aria-pressed:text-foreground aria-pressed:shadow-sm"
                    onClick={() => setTopicMode(isTopic)}>{label}</button>
                ))}
              </div>
              <div hidden={!topicMode}><TopicForm /></div>
              <div hidden={topicMode} className="space-y-4">
              <Dropzone onDrop={handleDrop} disabled={upload.isPending} />

              <div className="space-y-1.5">
                <label className="text-sm font-medium" htmlFor="pdf">
                  PDF file
                </label>
                <input
                  id="pdf"
                  ref={fileInput}
                  type="file"
                  accept="application/pdf,.pdf"
                  className="block w-full text-sm text-muted-foreground file:mr-3 file:rounded-md file:border file:border-input file:bg-secondary file:px-3 file:py-1.5 file:text-sm file:font-medium file:text-secondary-foreground"
                  onChange={(event) => {
                    const file = event.target.files?.[0] ?? null;
                    setSelectedFile(file);
                    if (file) setTitle(file.name.replace(/\.pdf$/i, ""));
                  }}
                />
                <p className="text-xs text-muted-foreground">
                  Up to 100 MB. Parsing runs locally in the background.
                </p>
              </div>

              <div className="space-y-1.5">
                <label className="text-sm font-medium" htmlFor="title">
                  Title (optional)
                </label>
                <Input
                  id="title"
                  value={title}
                  placeholder="Defaults to the file name"
                  onChange={(event) => setTitle(event.target.value)}
                />
              </div>

              <label className="block text-sm font-medium">Read with
                <select className="mt-1 block w-full rounded-md border bg-background p-2" value={engine}
                  onChange={event => setExtractor(event.target.value)}>
                  {EXTRACTORS.map(option => <option value={option.id} key={option.id}>{option.label}</option>)}
                </select>
              </label>
              {engine === "mineru" && (
                <label className="block text-sm font-medium">MinerU tier
                  <select className="mt-1 block w-full rounded-md border bg-background p-2" value={tier || capabilities.data?.mineru_tier || "flash"}
                    onChange={event => setTier(event.target.value)}>
                    {MINERU_TIERS.map(option => <option value={option.id} key={option.id}>{option.label}</option>)}
                  </select>
                </label>
              )}
              {needsMineru(engine) && capabilities.data && !advanced && <MineruSetup />}
              {capabilities.isError && <ErrorNote>{capabilities.error.message}</ErrorNote>}
              {upload.isError ? (
                <ErrorNote>{(upload.error as Error).message}</ErrorNote>
              ) : null}

              <Button
                className="w-full"
                disabled={!selectedFile || upload.isPending || needsMineru(engine)}
                onClick={() =>
                  upload.mutate({ file: selectedFile!, title: title.trim(), extractor: extractor || undefined,
                    mineruTier: engine === "mineru" ? tier || capabilities.data?.mineru_tier : undefined })
                }
              >
                {upload.isPending ? "Uploading…" : "Upload and parse"}
              </Button>
              </div>
            </CardContent>
          </Card>
        </div>

        {advanced && pending ? (
          <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
            <Card className="max-h-[95vh] w-full max-w-lg overflow-y-auto">
              <CardHeader>
                <CardTitle>Advanced upload</CardTitle>
              </CardHeader>
              <CardContent className="space-y-4">
                <p className="text-sm text-muted-foreground">
                  {pending.file.name} ·{" "}
                  {(pending.file.size / (1024 * 1024)).toFixed(1)} MB
                </p>

                <div className="space-y-1.5">
                  <label className="text-sm font-medium" htmlFor="adv-title">
                    Project title
                  </label>
                  <Input
                    id="adv-title"
                    value={pending.title}
                    onChange={(event) =>
                      setPending({ ...pending, title: event.target.value })
                    }
                  />
                </div>

                <div className="space-y-1.5">
                  <label className="text-sm font-medium" htmlFor="adv-extractor">
                    Extraction model
                  </label>
                  <select
                    id="adv-extractor"
                    value={pending.extractor}
                    onChange={(event) =>
                      setPending({ ...pending, extractor: event.target.value, modelPath: modelPathFor(event.target.value) })
                    }
                    className="h-9 w-full rounded-md border border-input bg-background px-3 py-1 text-sm"
                  >
                    {EXTRACTORS.map((option) => (
                      <option key={option.id} value={option.id}>
                        {option.label}
                      </option>
                    ))}
                  </select>
                  <p className="text-xs text-muted-foreground">
                    {EXTRACTORS.find((o) => o.id === pending.extractor)?.description}
                  </p>
                </div>

                {pending.extractor !== "pymupdf" && <>
                <div className="space-y-1.5">
                  <label className="text-sm font-medium" htmlFor="adv-device">
                    Inference runner
                  </label>
                  <select
                    id="adv-device"
                    value={pending.device}
                    onChange={(event) =>
                      setPending({ ...pending, device: event.target.value })
                    }
                    className="h-9 w-full rounded-md border border-input bg-background px-3 py-1 text-sm"
                  >
                    {devicesFor(pending.extractor).map((option) => (
                      <option key={option.id} value={option.id}>
                        {option.label}
                      </option>
                    ))}
                  </select>
                  {devices && pending.extractor === "docling" ? (
                    <p className="text-xs text-muted-foreground">
                      Available here: {devices.available.join(", ")}
                      {devices.cuda_available
                        ? ` — CUDA on ${devices.cuda_devices.join(", ") || "device"}`
                        : ""}
                    </p>
                  ) : null}
                </div>

                <div className="space-y-1.5">
                  <label className="text-sm font-medium" htmlFor="adv-model-path">
                    Model directory (optional)
                  </label>
                  <Input
                    id="adv-model-path"
                    value={pending.modelPath}
                    onChange={(event) =>
                      setPending({ ...pending, modelPath: event.target.value })
                    }
                    placeholder="Leave empty to use the default cache"
                  />
                </div>

                </>}
                {pending.extractor === "mineru" ? (
                  <div className="space-y-1.5">
                    <label className="text-sm font-medium" htmlFor="adv-tier">
                      MinerU tier
                    </label>
                    <select
                      id="adv-tier"
                      className="h-9 w-full rounded-md border border-input bg-background px-3 py-1 text-sm"
                      value={pending.mineruTier}
                      onChange={(event) => setPending({ ...pending, mineruTier: event.target.value })}
                    >
                      {MINERU_TIERS.map((option) => (
                        <option key={option.id} value={option.id}>
                          {option.label}
                        </option>
                      ))}
                    </select>
                  </div>
                ) : null}

                {needsMineru(pending.extractor) && capabilities.data && <MineruSetup />}
                {upload.isError ? (
                  <ErrorNote>{(upload.error as Error).message}</ErrorNote>
                ) : null}

                <div className="flex gap-2">
                  <Button
                    className="flex-1"
                    onClick={confirmAdvanced}
                    disabled={upload.isPending || needsMineru(pending.extractor)}
                  >
                    {upload.isPending ? "Uploading…" : "Confirm and upload"}
                  </Button>
                  <Button
                    variant="outline"
                    onClick={() => {
                      setAdvanced(false);
                      setPending(null);
                    }}
                    disabled={upload.isPending}
                  >
                    Cancel
                  </Button>
                </div>
              </CardContent>
            </Card>
          </div>
        ) : null}
        </Layout>

      {over ? (
        <div className="pointer-events-none fixed inset-0 z-40 border-4 border-primary/70 bg-primary/5">
          <div className="flex h-full items-center justify-center">
            <p className="rounded-md bg-background px-4 py-2 text-sm font-medium shadow">
              Drop the PDF to open it
            </p>
          </div>
        </div>
      ) : null}
    </div>
  );
}
