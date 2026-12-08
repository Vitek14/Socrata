import { useMemo, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate, useParams } from "react-router-dom";
import { api } from "@/api/client";
import type { ChunkSize } from "@/api/types";
import { openExternal } from "@/lib/desktop";
import { Layout, StatusBadge, ErrorNote, Spinner } from "@/components/Layout";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { useShortcuts } from "@/hooks/useShortcuts";
import { cn } from "@/lib/utils";

const CHUNK_OPTIONS: { value: ChunkSize; label: string; hint: string }[] = [
  { value: "small", label: "Small", hint: "Many short sessions" },
  { value: "medium", label: "Medium", hint: "Balanced sessions" },
  { value: "large", label: "Large", hint: "Few long sessions" },
];

export function ProjectPage() {
  const { projectId } = useParams();
  const id = Number(projectId);
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [chunkSize, setChunkSize] = useState<ChunkSize>("medium");
  const [pace, setPace] = useState("");

  const project = useQuery({
    queryKey: ["project", id],
    queryFn: () => api.getProject(id),
    enabled: Number.isFinite(id),
    refetchInterval: (query) => {
      const data = query.state.data as { status?: string } | undefined;
      return data?.status === "parsing" ? 2000 : false;
    },
  });

  const plan = useMutation({
    mutationFn: () => api.generatePlan(id, chunkSize, pace.trim() || undefined),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["project", id] });
    },
  });

  const start = useMutation({
    mutationFn: (planSessionId?: number) => api.startSession(id, planSessionId),
    onSuccess: async (session) => {
      await queryClient.invalidateQueries({ queryKey: ["project", id] });
      navigate(`/projects/${id}/read/${session.id}`);
    },
  });

  const reindex = useMutation({
    mutationFn: () => api.reindexProject(id),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["project", id] });
    },
  });

  // "G" then "G" opens the gaps space.
  const pendingG = useRef(false);

  useShortcuts(
    useMemo(
      () => [
        {
          keys: "p",
          description: "Generate the learning plan",
          action: () => {
            if (project.data?.status === "ready") plan.mutate();
          },
        },
        {
          keys: "r",
          description: "Start or continue reading",
          action: () => {
            const existing = project.data?.sessions[0];
            if (existing) {
              navigate(`/projects/${id}/read/${existing.id}`);
            } else {
              const first = project.data?.plan?.sessions[0];
              if (first) start.mutate(first.id);
            }
          },
        },
        {
          keys: "f",
          description: "Open the Socratic dialogue",
          action: () => {
            const existing = project.data?.sessions[0];
            if (existing) navigate(`/projects/${id}/socratic/${existing.id}`);
          },
        },
        {
          keys: "g",
          description: "Open the gaps space (press G twice)",
          action: () => {
            if (pendingG.current) {
              pendingG.current = false;
              navigate(`/projects/${id}/gaps`);
              return;
            }
            pendingG.current = true;
            window.setTimeout(() => {
              pendingG.current = false;
            }, 1200);
          },
        },
      ],
      [id, navigate, plan, project.data, start],
    ),
  );

  if (project.isLoading) {
    return (
      <Layout title="Project">
        <Spinner label="Loading project…" />
      </Layout>
    );
  }

  if (project.isError || !project.data) {
    return (
      <Layout title="Project" back={{ to: "/", label: "All projects" }}>
        <ErrorNote>{(project.error as Error)?.message ?? "Project not found"}</ErrorNote>
      </Layout>
    );
  }

  const data = project.data;

  return (
    <Layout
      title={data.title}
      back={{ to: "/", label: "All projects" }}
      subtitle={
        <span className="flex flex-wrap items-center gap-2">
          <StatusBadge status={data.status} />
          <span>{data.page_count} pages</span>
          <span>·</span>
          <span>{data.chapters.length} chapters</span>
          <span>·</span>
          <span>{data.images.length} images</span>
          <span>·</span>
          <span>
            {data.indexed_chunks > 0
              ? `${data.indexed_chunks} passages indexed`
              : "not indexed"}
          </span>
        </span>
      }
      actions={
        <>
          <Button variant="outline" onClick={() => navigate(`/projects/${id}/gaps`)}>
            Gaps ({data.gaps.length})
          </Button>
          <Button
            variant="outline"
            onClick={() => void openExternal(api.originalDocumentUrl(id))}
            title="Open the original PDF"
          >
            Original
          </Button>
          <Button
            variant="outline"
            onClick={() => reindex.mutate()}
            disabled={reindex.isPending || data.status !== "ready"}
            title="Rebuild the vector index"
          >
            {reindex.isPending ? "Reindexing…" : "Reindex"}
          </Button>
          {data.sessions[0] ? (
            <Button onClick={() => navigate(`/projects/${id}/read/${data.sessions[0].id}`)}>
              Continue reading
            </Button>
          ) : null}
        </>
      }
    >
      {data.error ? <ErrorNote>{data.error}</ErrorNote> : null}

      <div className="grid gap-6 lg:grid-cols-[360px_1fr]">
        <div className="space-y-6">
          <Card>
            <CardHeader>
              <CardTitle>Learning plan</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="space-y-1.5">
                <label className="text-sm font-medium">Chunk size</label>
                <div className="grid gap-2">
                  {CHUNK_OPTIONS.map((option) => (
                    <button
                      key={option.value}
                      type="button"
                      onClick={() => setChunkSize(option.value)}
                      className={cn(
                        "rounded-md border px-3 py-2 text-left text-sm transition-colors",
                        chunkSize === option.value
                          ? "border-primary bg-primary/10"
                          : "border-input hover:bg-accent",
                      )}
                    >
                      <span className="font-medium">{option.label}</span>
                      <span className="ml-2 text-xs text-muted-foreground">
                        {option.hint}
                      </span>
                    </button>
                  ))}
                </div>
              </div>

              <div className="space-y-1.5">
                <label className="text-sm font-medium" htmlFor="pace">
                  Pace (optional)
                </label>
                <input
                  id="pace"
                  value={pace}
                  onChange={(event) => setPace(event.target.value)}
                  placeholder="e.g. 30 minutes per session"
                  className="h-9 w-full rounded-md border border-input bg-background px-3 py-1 text-sm"
                />
              </div>

              {plan.isError ? <ErrorNote>{(plan.error as Error).message}</ErrorNote> : null}

              <Button
                className="w-full"
                onClick={() => plan.mutate()}
                disabled={plan.isPending || data.status !== "ready"}
              >
                {plan.isPending
                  ? "Generating…"
                  : data.plan
                    ? "Regenerate plan"
                    : "Generate plan"}
              </Button>

              {data.status !== "ready" ? (
                <p className="text-xs text-muted-foreground">
                  A plan can only be generated once parsing has finished.
                </p>
              ) : null}
            </CardContent>
          </Card>

          {data.outline.length > 0 ? (
            <Card>
              <CardHeader>
                <CardTitle>Document outline</CardTitle>
              </CardHeader>
              <CardContent>
                <ul className="space-y-1 text-sm">
                  {data.outline.slice(0, 60).map((heading, index) => (
                    <li
                      key={`${heading.page}-${index}`}
                      className="flex gap-2 text-muted-foreground"
                      style={{ paddingLeft: `${(heading.level - 1) * 12}px` }}
                    >
                      <span className="tabular-nums text-xs">p.{heading.page}</span>
                      <span className="truncate">{heading.title}</span>
                    </li>
                  ))}
                </ul>
              </CardContent>
            </Card>
          ) : null}
        </div>

        <div className="space-y-4">
          {!data.plan ? (
            <Card>
              <CardContent className="py-10 text-center text-sm text-muted-foreground">
                No plan yet. Pick a chunk size and generate one — the planner only
                sees the document's headings, never the text itself.
              </CardContent>
            </Card>
          ) : (
            <>
              <p className="text-xs text-muted-foreground">
                {data.plan.sessions.length} sessions · chunk size {data.plan.chunk_size}
                {data.plan.model ? ` · model ${data.plan.model}` : ""}
              </p>
              {data.plan.sessions.map((planSession) => {
                const existing = data.sessions.find(
                  (s) => s.plan_session_id === planSession.id,
                );
                return (
                  <Card key={planSession.id}>
                    <CardHeader className="pb-3">
                      <div className="flex items-start justify-between gap-3">
                        <div>
                          <CardTitle className="text-base">
                            {planSession.order + 1}. {planSession.title}
                          </CardTitle>
                          <p className="mt-1 text-xs text-muted-foreground">
                            pages {planSession.page_start}–{planSession.page_end} ·{" "}
                            ~{planSession.estimated_minutes} min · chapters{" "}
                            {planSession.chapter_indexes
                              .map((i) => i + 1)
                              .join(", ")}
                          </p>
                        </div>
                        {existing ? (
                          <Button
                            size="sm"
                            variant="outline"
                            onClick={() =>
                              navigate(`/projects/${id}/read/${existing.id}`)
                            }
                          >
                            {existing.status === "completed" ? "Review" : "Continue"}
                          </Button>
                        ) : (
                          <Button
                            size="sm"
                            onClick={() => start.mutate(planSession.id)}
                            disabled={start.isPending}
                          >
                            Start
                          </Button>
                        )}
                      </div>
                    </CardHeader>
                    {planSession.objectives.length > 0 ? (
                      <CardContent>
                        <p className="mb-1.5 text-xs font-medium uppercase tracking-wide text-muted-foreground">
                          Objectives
                        </p>
                        <ul className="list-inside list-disc space-y-0.5 text-sm text-muted-foreground">
                          {planSession.objectives.map((objective, index) => (
                            <li key={index}>{objective}</li>
                          ))}
                        </ul>
                      </CardContent>
                    ) : null}
                  </Card>
                );
              })}
            </>
          )}
        </div>
      </div>
    </Layout>
  );
}
