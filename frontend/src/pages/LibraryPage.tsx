import { useMemo, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router-dom";
import { api } from "@/api/client";
import { Dropzone, isPdf, type DroppedFile } from "@/components/Dropzone";
import { Layout, StatusBadge, ErrorNote, Spinner } from "@/components/Layout";
import { RuntimeNotice } from "@/components/RuntimeNotice";
import { LlmNotice } from "@/components/LlmNotice";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { useShortcuts } from "@/hooks/useShortcuts";
import { useDropTarget } from "@/lib/useDropTarget";
import { DEVICES, EXTRACTORS, MINERU_TIERS } from "./providerPresets";

interface PendingUpload {
  file: File;
  title: string;
  extractor: string;
  device: string;
  modelPath: string;
}

export function LibraryPage() {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const fileInput = useRef<HTMLInputElement>(null);
  const [title, setTitle] = useState("");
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
    }) =>
      api.uploadProject(payload.file, payload.title || undefined, {
        extractor: payload.extractor,
        device: payload.device,
        modelPath: payload.modelPath,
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
    onSuccess: async () => {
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

  const handleDrop = (dropped: DroppedFile) => {
    setSelectedFile(dropped.file);
    setTitle(dropped.file.name.replace(/\.pdf$/i, ""));
    setAdvanced(dropped.advanced);
    if (dropped.advanced) {
      setPending({
        file: dropped.file,
        title: dropped.file.name.replace(/\.pdf$/i, ""),
        extractor: capabilities.data?.default_extractor ?? "docling",
        device: "auto",
        modelPath: "",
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
    });
  };

  const devices = capabilities.data?.devices;

  return (
    <div {...handlers} className="relative min-h-screen">
      <Layout
        title="Socrata"
        subtitle="Upload a paper or book chapter, get a study plan, and be questioned on what you read."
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
        <RuntimeNotice />

        <div className="grid gap-6 lg:grid-cols-[1fr_380px]">
          <div className="space-y-3">
            {projects.isLoading ? (
              <Spinner label="Loading projects…" />
            ) : projects.isError ? (
              <ErrorNote>
                Could not load projects: {(projects.error as Error).message}
              </ErrorNote>
            ) : projects.data && projects.data.length > 0 ? (
              projects.data.map((project) => (
                <Card key={project.id}>
                  <CardHeader className="flex-row items-center justify-between gap-3 pb-3">
                    <div>
                      <CardTitle>
                        <Link
                          to={`/projects/${project.id}`}
                          className="hover:underline"
                        >
                          {project.title}
                        </Link>
                      </CardTitle>
                      <p className="mt-1 text-xs text-muted-foreground">
                        {project.source_filename} · {project.page_count} pages
                      </p>
                    </div>
                    <div className="flex items-center gap-2">
                      <StatusBadge status={project.status} />
                      <Button
                        variant="ghost"
                        size="sm"
                        onClick={() => remove.mutate(project.id)}
                        disabled={remove.isPending}
                      >
                        Delete
                      </Button>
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
                  No projects yet. Upload a PDF to get started.
                </CardContent>
              </Card>
            )}
          </div>

          <Card className="h-fit">
            <CardHeader>
              <CardTitle>New project</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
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
                  Parsing runs in the background. Keep the file reasonably small (a
                  chapter or a paper).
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

              {upload.isError ? (
                <ErrorNote>{(upload.error as Error).message}</ErrorNote>
              ) : null}

              <Button
                className="w-full"
                disabled={!selectedFile || upload.isPending}
                onClick={() =>
                  upload.mutate({ file: selectedFile!, title: title.trim() })
                }
              >
                {upload.isPending ? "Uploading…" : "Upload and parse"}
              </Button>
            </CardContent>
          </Card>
        </div>

        {advanced && pending ? (
          <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
            <Card className="w-full max-w-lg">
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
                      setPending({ ...pending, extractor: event.target.value })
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
                    {DEVICES.map((option) => (
                      <option key={option.id} value={option.id}>
                        {option.label}
                      </option>
                    ))}
                  </select>
                  {devices ? (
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

                {pending.extractor === "mineru" ? (
                  <div className="space-y-1.5">
                    <label className="text-sm font-medium" htmlFor="adv-tier">
                      MinerU tier
                    </label>
                    <select
                      id="adv-tier"
                      className="h-9 w-full rounded-md border border-input bg-background px-3 py-1 text-sm"
                      defaultValue="standard"
                    >
                      {MINERU_TIERS.map((option) => (
                        <option key={option.id} value={option.id}>
                          {option.label}
                        </option>
                      ))}
                    </select>
                  </div>
                ) : null}

                {upload.isError ? (
                  <ErrorNote>{(upload.error as Error).message}</ErrorNote>
                ) : null}

                <div className="flex gap-2">
                  <Button
                    className="flex-1"
                    onClick={confirmAdvanced}
                    disabled={upload.isPending}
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
