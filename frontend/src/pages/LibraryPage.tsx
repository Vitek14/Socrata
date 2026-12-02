import { useMemo, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router-dom";
import { api } from "@/api/client";
import { Layout, StatusBadge, ErrorNote, Spinner } from "@/components/Layout";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { useShortcuts } from "@/hooks/useShortcuts";
import { useAppearanceStore } from "@/stores/appearance";

export function LibraryPage() {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const fileInput = useRef<HTMLInputElement>(null);
  const [title, setTitle] = useState("");
  const [selectedFile, setSelectedFile] = useState<File | null>(null);

  const projects = useQuery({
    queryKey: ["projects"],
    queryFn: api.listProjects,
    refetchInterval: (query) => {
      const data = query.state.data as { status: string }[] | undefined;
      return data?.some((p) => p.status === "parsing") ? 2000 : false;
    },
  });

  const upload = useMutation({
    mutationFn: () => {
      if (!selectedFile) throw new Error("No file selected");
      return api.uploadProject(selectedFile, title.trim() || undefined);
    },
    onSuccess: async () => {
      setSelectedFile(null);
      setTitle("");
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

  const setTheme = useAppearanceStore((state) => state.setTheme);
  const theme = useAppearanceStore((state) => state.theme);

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
        {
          keys: "t",
          description: "Toggle dark mode",
          action: () => setTheme(theme === "dark" ? "light" : "dark"),
        },
      ],
      [setTheme, theme],
    ),
  );

  return (
    <Layout
      title="Socrata"
      subtitle="Upload a paper or book chapter, get a study plan, and be questioned on what you read."
      actions={
        <Button variant="outline" onClick={() => navigate("/settings")}>
          Settings
        </Button>
      }
    >
      <div className="grid gap-6 lg:grid-cols-[1fr_360px]">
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
                onChange={(event) => setSelectedFile(event.target.files?.[0] ?? null)}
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
              onClick={() => upload.mutate()}
            >
              {upload.isPending ? "Uploading…" : "Upload and parse"}
            </Button>
          </CardContent>
        </Card>
      </div>
    </Layout>
  );
}
