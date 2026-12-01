import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useParams } from "react-router-dom";
import { api } from "@/api/client";
import { Layout, ErrorNote, Spinner } from "@/components/Layout";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Textarea } from "@/components/ui/input";
import { cn } from "@/lib/utils";

export function GapsPage() {
  const { projectId } = useParams();
  const id = Number(projectId);
  const queryClient = useQueryClient();

  const [text, setText] = useState("");
  const [detail, setDetail] = useState("");
  const [chapterId, setChapterId] = useState<string>("");

  const project = useQuery({
    queryKey: ["project", id],
    queryFn: () => api.getProject(id),
    enabled: Number.isFinite(id),
  });

  const create = useMutation({
    mutationFn: () =>
      api.createGap(id, {
        text: text.trim(),
        detail: detail.trim(),
        chapter_id: chapterId ? Number(chapterId) : null,
      }),
    onSuccess: async () => {
      setText("");
      setDetail("");
      setChapterId("");
      await queryClient.invalidateQueries({ queryKey: ["project", id] });
    },
  });

  const toggle = useMutation({
    mutationFn: ({ gapId, resolved }: { gapId: number; resolved: boolean }) =>
      api.updateGap(id, gapId, { resolved }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["project", id] });
    },
  });

  const remove = useMutation({
    mutationFn: (gapId: number) => api.deleteGap(id, gapId),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["project", id] });
    },
  });

  const grouped = useMemo(() => {
    const gaps = project.data?.gaps ?? [];
    const map = new Map<string, typeof gaps>();
    for (const gap of gaps) {
      const key = gap.chapter_title ?? "General";
      const bucket = map.get(key) ?? [];
      bucket.push(gap);
      map.set(key, bucket);
    }
    return Array.from(map.entries());
  }, [project.data]);

  if (project.isLoading) {
    return (
      <Layout title="Knowledge gaps">
        <Spinner label="Loading gaps…" />
      </Layout>
    );
  }

  return (
    <Layout
      title="Knowledge gaps"
      back={{ to: `/projects/${id}`, label: "Back to project" }}
      subtitle="Everything you did not understand yet, collected in one place."
    >
      <div className="grid gap-6 lg:grid-cols-[1fr_340px]">
        <div className="space-y-5">
          {grouped.length === 0 ? (
            <Card>
              <CardContent className="py-10 text-center text-sm text-muted-foreground">
                No gaps recorded yet. Gaps detected during the dialogue appear
                here automatically, and you can add your own.
              </CardContent>
            </Card>
          ) : (
            grouped.map(([chapterTitle, gaps]) => (
              <Card key={chapterTitle}>
                <CardHeader className="pb-3">
                  <CardTitle className="text-base">{chapterTitle}</CardTitle>
                </CardHeader>
                <CardContent className="space-y-2">
                  {gaps.map((gap) => (
                    <div
                      key={gap.id}
                      className={cn(
                        "flex items-start justify-between gap-3 rounded-md border border-border px-3 py-2",
                        gap.resolved && "opacity-60",
                      )}
                    >
                      <div className="min-w-0">
                        <p
                          className={cn(
                            "text-sm",
                            gap.resolved && "line-through",
                          )}
                        >
                          {gap.text}
                        </p>
                        {gap.detail ? (
                          <p className="mt-0.5 text-xs text-muted-foreground">
                            {gap.detail}
                          </p>
                        ) : null}
                        <p className="mt-1 text-[11px] uppercase tracking-wide text-muted-foreground">
                          {gap.source === "detected" ? "Detected" : "Manual"}
                          {gap.resolved ? " · resolved" : ""}
                        </p>
                      </div>
                      <div className="flex shrink-0 gap-1">
                        <Button
                          size="sm"
                          variant="ghost"
                          onClick={() =>
                            toggle.mutate({
                              gapId: gap.id,
                              resolved: !gap.resolved,
                            })
                          }
                        >
                          {gap.resolved ? "Reopen" : "Resolve"}
                        </Button>
                        <Button
                          size="sm"
                          variant="ghost"
                          onClick={() => remove.mutate(gap.id)}
                        >
                          Delete
                        </Button>
                      </div>
                    </div>
                  ))}
                </CardContent>
              </Card>
            ))
          )}
        </div>

        <Card className="h-fit lg:sticky lg:top-8">
          <CardHeader>
            <CardTitle>Add a gap</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            <div className="space-y-1.5">
              <label className="text-sm font-medium" htmlFor="gap-text">
                What is unclear?
              </label>
              <Textarea
                id="gap-text"
                value={text}
                onChange={(event) => setText(event.target.value)}
                placeholder="e.g. I don't understand how the attention mechanism scales"
              />
            </div>
            <div className="space-y-1.5">
              <label className="text-sm font-medium" htmlFor="gap-detail">
                Notes (optional)
              </label>
              <Input
                id="gap-detail"
                value={detail}
                onChange={(event) => setDetail(event.target.value)}
                placeholder="Extra context"
              />
            </div>
            <div className="space-y-1.5">
              <label className="text-sm font-medium" htmlFor="gap-chapter">
                Chapter (optional)
              </label>
              <select
                id="gap-chapter"
                value={chapterId}
                onChange={(event) => setChapterId(event.target.value)}
                className="h-9 w-full rounded-md border border-input bg-background px-3 py-1 text-sm"
              >
                <option value="">General</option>
                {(project.data?.chapters ?? []).map((chapter) => (
                  <option key={chapter.id} value={chapter.id}>
                    {chapter.index + 1}. {chapter.title}
                  </option>
                ))}
              </select>
            </div>

            {create.isError ? (
              <ErrorNote>{(create.error as Error).message}</ErrorNote>
            ) : null}

            <Button
              className="w-full"
              disabled={!text.trim() || create.isPending}
              onClick={() => create.mutate()}
            >
              {create.isPending ? "Saving…" : "Add gap"}
            </Button>
          </CardContent>
        </Card>
      </div>
    </Layout>
  );
}
