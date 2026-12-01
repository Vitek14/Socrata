import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useNavigate, useParams } from "react-router-dom";
import { api } from "@/api/client";
import { Layout, ErrorNote, Spinner } from "@/components/Layout";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

export function ReadingPage() {
  const { projectId, sessionId } = useParams();
  const id = Number(projectId);
  const navigate = useNavigate();
  const [showText, setShowText] = useState(true);

  const session = useQuery({
    queryKey: ["session", Number(sessionId)],
    queryFn: () => api.getSession(Number(sessionId)),
    enabled: Number.isFinite(Number(sessionId)),
  });

  const project = useQuery({
    queryKey: ["project", id],
    queryFn: () => api.getProject(id),
    enabled: Number.isFinite(id),
  });

  const images = useMemo(
    () =>
      (project.data?.images ?? []).filter((image) => {
        const chapter = session.data?.chapter;
        if (!chapter) return false;
        return (
          image.page_number >= chapter.start_page && image.page_number <= chapter.end_page
        );
      }),
    [project.data, session.data],
  );

  if (session.isLoading) {
    return (
      <Layout title="Reading">
        <Spinner label="Loading session…" />
      </Layout>
    );
  }

  if (session.isError || !session.data) {
    return (
      <Layout title="Reading" back={{ to: `/projects/${id}`, label: "Back to project" }}>
        <ErrorNote>{(session.error as Error)?.message ?? "Session not found"}</ErrorNote>
      </Layout>
    );
  }

  const data = session.data;
  const chapter = data.chapter;
  const dialogueDone = data.status === "completed";

  return (
    <Layout
      title={chapter?.title ?? "Reading"}
      back={{ to: `/projects/${id}`, label: "Back to project" }}
      subtitle={
        chapter
          ? `Pages ${chapter.start_page}–${chapter.end_page}${
              data.plan_session?.estimated_minutes
                ? ` · ~${data.plan_session.estimated_minutes} min`
                : ""
            }`
          : undefined
      }
      actions={
        <Button variant="outline" onClick={() => setShowText((value) => !value)}>
          {showText ? "Hide text" : "Show text"}
        </Button>
      }
    >
      <div className="grid gap-6 lg:grid-cols-[1fr_320px]">
        <div className="space-y-4">
          {chapter?.learning_objectives.length ? (
            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-sm uppercase tracking-wide text-muted-foreground">
                  Learning objectives
                </CardTitle>
              </CardHeader>
              <CardContent>
                <ul className="list-inside list-disc space-y-1 text-sm text-muted-foreground">
                  {chapter.learning_objectives.map((objective, index) => (
                    <li key={index}>{objective}</li>
                  ))}
                </ul>
              </CardContent>
            </Card>
          ) : null}

          {showText && chapter ? (
            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-sm uppercase tracking-wide text-muted-foreground">
                  Chapter text
                </CardTitle>
              </CardHeader>
              <CardContent>
                <div className="prose-reading text-muted-foreground">
                  {chapter.text || "No text was extracted for this chapter."}
                </div>
              </CardContent>
            </Card>
          ) : null}

          {images.length > 0 ? (
            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-sm uppercase tracking-wide text-muted-foreground">
                  Figures ({images.length})
                </CardTitle>
              </CardHeader>
              <CardContent className="grid gap-4 sm:grid-cols-2">
                {images.map((image) => (
                  <figure key={image.id}>
                    <img
                      src={image.url}
                      alt={image.caption || `Figure on page ${image.page_number}`}
                      className="w-full rounded-md border border-border bg-white"
                      loading="lazy"
                    />
                    <figcaption className="mt-1 text-xs text-muted-foreground">
                      p.{image.page_number}
                      {image.caption ? ` · ${image.caption}` : ""}
                    </figcaption>
                  </figure>
                ))}
              </CardContent>
            </Card>
          ) : null}
        </div>

        <div className="space-y-4 lg:sticky lg:top-8 lg:h-fit">
          <Card>
            <CardHeader>
              <CardTitle className="text-base">
                {dialogueDone ? "Dialogue complete" : "Done reading?"}
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-3">
              {dialogueDone ? (
                <>
                  {data.summary ? (
                    <p className="text-sm text-muted-foreground">{data.summary}</p>
                  ) : null}
                  <Button
                    className="w-full"
                    onClick={() => navigate(`/projects/${id}/socratic/${data.id}`)}
                  >
                    Review the dialogue
                  </Button>
                </>
              ) : (
                <>
                  <p className="text-sm text-muted-foreground">
                    When you finish this chapter, Socrata will question you on it
                    instead of lecturing you.
                  </p>
                  <Button
                    className="w-full"
                    onClick={() => navigate(`/projects/${id}/socratic/${data.id}`)}
                  >
                    I finished this chapter
                  </Button>
                </>
              )}
            </CardContent>
          </Card>
        </div>
      </div>
    </Layout>
  );
}
