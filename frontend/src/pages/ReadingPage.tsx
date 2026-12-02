import { useEffect, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useNavigate, useParams } from "react-router-dom";
import { api } from "@/api/client";
import { Layout, ErrorNote, Spinner } from "@/components/Layout";
import { Markdown } from "@/components/Markdown";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { useShortcuts } from "@/hooks/useShortcuts";
import { useAppearanceStore, type FontSize } from "@/stores/appearance";

const SIZE_ORDER: FontSize[] = ["small", "medium", "large", "xlarge"];

export function ReadingPage() {
  const { projectId, sessionId } = useParams();
  const id = Number(projectId);
  const navigate = useNavigate();
  const [showText, setShowText] = useState(true);
  const [zen, setZen] = useState(false);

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

  // Zen mode is a full-screen reading surface: no chrome, no side panel.
  useEffect(() => {
    if (!zen) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") setZen(false);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [zen]);

  const fontSize = useAppearanceStore((state) => state.fontSize);
  const setFontSize = useAppearanceStore((state) => state.setFontSize);

  useShortcuts(
    useMemo(
      () => [
        {
          keys: "z",
          description: "Toggle zen mode",
          action: () => setZen((value) => !value),
        },
        {
          keys: "+",
          description: "Increase the font size",
          action: () => {
            const index = SIZE_ORDER.indexOf(fontSize);
            if (index < SIZE_ORDER.length - 1) setFontSize(SIZE_ORDER[index + 1]);
          },
        },
        {
          keys: "=",
          description: "Increase the font size",
          action: () => {
            const index = SIZE_ORDER.indexOf(fontSize);
            if (index < SIZE_ORDER.length - 1) setFontSize(SIZE_ORDER[index + 1]);
          },
        },
        {
          keys: "-",
          description: "Decrease the font size",
          action: () => {
            const index = SIZE_ORDER.indexOf(fontSize);
            if (index > 0) setFontSize(SIZE_ORDER[index - 1]);
          },
        },
      ],
      [fontSize, setFontSize],
    ),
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

  if (zen) {
    return (
      <div className="min-h-screen bg-background">
        <div className="sticky top-0 z-10 flex items-center justify-between gap-3 border-b border-border bg-background/95 px-5 py-3 backdrop-blur">
          <div className="min-w-0">
            <p className="truncate text-sm font-medium">
              {chapter?.title ?? "Reading"}
            </p>
            {chapter ? (
              <p className="text-xs text-muted-foreground">
                pages {chapter.start_page}–{chapter.end_page}
              </p>
            ) : null}
          </div>
          <div className="flex shrink-0 gap-2">
            <Button variant="ghost" size="sm" onClick={() => setShowText((v) => !v)}>
              {showText ? "Hide text" : "Show text"}
            </Button>
            <Button variant="outline" size="sm" onClick={() => setZen(false)}>
              Exit zen (Esc)
            </Button>
          </div>
        </div>

        <main className="mx-auto w-full max-w-3xl px-6 py-10">
          {chapter?.learning_objectives.length ? (
            <div className="mb-8 rounded-lg border border-border bg-muted/40 p-5">
              <p className="mb-2 text-xs font-medium uppercase tracking-wide text-muted-foreground">
                Learning objectives
              </p>
              <ul className="list-inside list-disc space-y-1 text-sm text-muted-foreground">
                {chapter.learning_objectives.map((objective, index) => (
                  <li key={index}>{objective}</li>
                ))}
              </ul>
            </div>
          ) : null}

          {showText ? (
            <Markdown className="reading-surface leading-[1.8]">
              {chapter?.text ?? ""}
            </Markdown>
          ) : null}

          {images.length > 0 ? (
            <div className="mt-10 space-y-6">
              {images.map((image) => (
                <figure key={image.id}>
                  <img
                    src={image.url}
                    alt={image.caption || `Figure on page ${image.page_number}`}
                    className="w-full rounded-md border border-border bg-white"
                    loading="lazy"
                  />
                  <figcaption className="mt-1.5 text-xs text-muted-foreground">
                    p.{image.page_number}
                    {image.caption ? ` · ${image.caption}` : ""}
                  </figcaption>
                </figure>
              ))}
            </div>
          ) : null}
        </main>
      </div>
    );
  }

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
        <>
          <Button variant="outline" onClick={() => setShowText((value) => !value)}>
            {showText ? "Hide text" : "Show text"}
          </Button>
          <Button variant="outline" onClick={() => setZen(true)}>
            Zen mode
          </Button>
        </>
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
                <Markdown className="reading-surface leading-[1.8]">{chapter.text}</Markdown>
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
