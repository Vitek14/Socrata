import { useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate, useParams } from "react-router-dom";
import { api } from "@/api/client";
import { streamSocratic } from "@/api/stream";
import { Layout, ErrorNote, Spinner } from "@/components/Layout";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Textarea } from "@/components/ui/input";
import { cn } from "@/lib/utils";

interface Task {
  title?: string;
  prompt?: string;
  kind?: string;
  expects?: string;
}

interface Check {
  verdict?: string;
  feedback?: string;
}

interface Bubble {
  role: "user" | "assistant";
  content: string;
  /** question | answer | closing | task | check — and "covered"/"retrieved"
   * while filtering, which are bookkeeping and never rendered. */
  kind?: string;
  task?: Task;
  check?: Check;
}

/** Read a stored task or verdict message, which travels as JSON. */
function parseJson<T>(content: string): T | null {
  try {
    const value = JSON.parse(content);
    return typeof value === "object" && value !== null ? (value as T) : null;
  } catch {
    return null;
  }
}

/**
 * Remove the reserved markers the backend uses for coverage and gaps.
 * Messages stored before the backend learned to strip them may still carry
 * them, so the UI cleans them up too.
 */
function stripMarkers(text: string): string {
  // Markers are written by a model and are sometimes a bracket short —
  // [[GAPS:[]] instead of [[GAPS:[]]] — so the closing brackets are loose.
  const cleaned = text
    .replace(
      /\[\[(?:STATUS:(?:ask|close)|COVERED:\[?[0-9,\s]*\]?|GAPS:\[[^\[\]]*\])\]{1,2}/g,
      "",
    )
    .replace(/\[\[(?:STATUS|COVERED|GAPS)\b[^\]\n]{0,300}\]{0,2}/g, "")
    .trim();

  // A marker that has not finished streaming yet would otherwise flash as
  // raw "[[" text and vanish a moment later; hide the fragment until the
  // rest of it arrives.
  const unfinished = cleaned.lastIndexOf("[[");
  if (unfinished !== -1 && cleaned.indexOf("]]", unfinished) === -1) {
    return cleaned.slice(0, unfinished).trim();
  }

  return cleaned;
}

export function SocraticPage() {
  const { projectId, sessionId } = useParams();
  const id = Number(projectId);
  const sid = Number(sessionId);
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const [bubbles, setBubbles] = useState<Bubble[]>([]);
  const [streaming, setStreaming] = useState(false);
  const [draft, setDraft] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(false);
  const [covered, setCovered] = useState<string[]>([]);
  const [remaining, setRemaining] = useState<string[]>([]);
  const [gaps, setGaps] = useState<string[]>([]);
  const [retrieved, setRetrieved] = useState<
    { chapter_title: string; page_start: number; page_end: number; score: number }[]
  >([]);
  const bottomRef = useRef<HTMLDivElement>(null);
  const startedRef = useRef(false);

  const session = useQuery({
    queryKey: ["session", sid],
    queryFn: () => api.getSession(sid),
    enabled: Number.isFinite(sid),
  });

  // Gaps for the whole project, so the counter is right on reload.
  const projectGaps = useQuery({
    queryKey: ["project-gaps", id],
    queryFn: () => api.listGaps(id),
    enabled: Number.isFinite(id),
  });

  const history = useQuery({
    queryKey: ["messages", sid],
    queryFn: () => api.listMessages(sid),
    enabled: Number.isFinite(sid),
  });

  // The passages the tutor was given on the last turn, so the panel
  // survives a reload.
  const context = useQuery({
    queryKey: ["session-context", sid],
    queryFn: () => api.getSessionContext(sid),
    enabled: Number.isFinite(sid),
  });

  useEffect(() => {
    if (!history.data || bubbles.length > 0 || startedRef.current) return;
    setBubbles(
      history.data
        .map((message): Bubble => {
          if (message.kind === "task") {
            return {
              role: "assistant",
              content: "",
              kind: "task",
              task: parseJson<Task>(message.content) ?? undefined,
            };
          }
          if (message.kind === "check") {
            return {
              role: "assistant",
              content: "",
              kind: "check",
              check: parseJson<Check>(message.content) ?? undefined,
            };
          }
          return {
            role: message.role,
            content: stripMarkers(message.content),
            kind: message.kind as Bubble["kind"],
          };
        })
        // Coverage bookkeeping is not something the student needs to read.
        .filter((bubble) => bubble.kind !== "covered" && bubble.kind !== "retrieved"),
    );
    if (history.data.some((message) => message.kind === "closing")) setDone(true);
  }, [history.data, bubbles.length]);

  // Restore the objectives already demonstrated (the backend persists them).
  useEffect(() => {
    if (!session.data) return;
    setCovered(session.data.covered_objectives);
    setRemaining(
      (session.data.chapter?.learning_objectives ?? []).filter(
        (objective) => !session.data!.covered_objectives.includes(objective),
      ),
    );
  }, [session.data]);

  // Restore the passages shown to the tutor on the last turn.
  useEffect(() => {
    if (!context.data?.retrieved?.length) return;
    setRetrieved(context.data.retrieved);
  }, [context.data]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [bubbles]);

  const runTurn = async (path: string, body: unknown, answer?: string) => {
    let receivedTurn = false;
    let failure = "";
    setError(null);
    setStreaming(true);
    setBubbles((previous) => [...previous, { role: "assistant", content: "" }]);

    await streamSocratic(path, body, {
      onDelta: (text) =>
        setBubbles((previous) => {
          if (previous.length === 0) return previous;
          const last = previous[previous.length - 1];
          if (last.role !== "assistant") return previous;
          const updated = [...previous];
          updated[updated.length - 1] = {
            ...last,
            content: stripMarkers(last.content + text),
          };
          return updated;
        }),
      onTurn: (payload) => {
        receivedTurn = true;
        const coveredObjectives = (payload.covered_objectives as string[]) ?? [];
        const remainingObjectives = (payload.remaining_objectives as string[]) ?? [];
        const newGaps = (payload.gaps as string[]) ?? [];
        const passages = (payload.retrieved as typeof retrieved) ?? [];
        setCovered(coveredObjectives);
        setRemaining(remainingObjectives);
        setGaps((previous) => [...previous, ...newGaps]);
        setRetrieved(passages);
        // Replace the streaming placeholder with the same sequence as history.
        const task = payload.task as Task | null | undefined;
        const check = payload.check as Check | null | undefined;
        const content = String(payload.text ?? "").trim();
        const turn: Bubble[] = [];
        if (task) turn.push({ role: "assistant", content: "", kind: "task", task });
        if (check) turn.push({ role: "assistant", content: "", kind: "check", check });
        if (content) turn.push({ role: "assistant", content });
        setBubbles(previous => [...previous.slice(0, -1), ...turn]);

        if (payload.done) setDone(true);
      },
      onDone: () => {
        setDone(true);
      },
      onError: (detail) => { failure = detail; },
    }).catch((err: Error) => { failure = err.message; });

    if (!receivedTurn) {
      setError(failure || "The connection closed before the tutor finished.");
      // Neither an unanswered question nor a failed submission is in history.
      // Preserve the student's work and let them decide whether to retry.
      setBubbles(previous => previous.slice(0, answer ? -2 : -1));
      if (answer) setDraft(answer);
    }
    setStreaming(false);
    void queryClient.invalidateQueries({ queryKey: ["progress"] });
    void queryClient.invalidateQueries({ queryKey: ["project-gaps", id] });
    await queryClient.invalidateQueries({ queryKey: ["session", sid] });
    await queryClient.invalidateQueries({ queryKey: ["messages", sid] });
    await queryClient.invalidateQueries({ queryKey: ["project", id] });
  };

  useEffect(() => {
    if (startedRef.current) return;
    if (!session.data) return;
    if (session.data.status === "completed") {
      setDone(true);
      return;
    }
    if (session.data.current_turn > 0) return;
    startedRef.current = true;
    void runTurn(`/api/sessions/${sid}/socratic/start`, { max_turns: null });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [session.data]);

  const sendReply = async () => {
    const content = draft.trim();
    if (!content || streaming) return;
    setDraft("");
    setBubbles((previous) => [...previous, { role: "user", content, kind: "answer" }]);
    await runTurn(`/api/sessions/${sid}/socratic/reply`, { content }, content);
  };

  if (session.isLoading) {
    return (
      <Layout title="Dialogue">
        <Spinner label="Loading dialogue…" />
      </Layout>
    );
  }

  if (session.isError || !session.data) {
    return (
      <Layout title="Dialogue" back={{ to: `/projects/${id}`, label: "Back to project" }}>
        <ErrorNote>{(session.error as Error)?.message ?? "Session not found"}</ErrorNote>
      </Layout>
    );
  }

  const data = session.data;
  const objectives = data.chapter?.learning_objectives ?? [];

  return (
    <Layout
      title="Socratic dialogue"
      back={{ to: `/projects/${id}/read/${sid}`, label: "Back to reading" }}
      subtitle={data.chapter?.title}
      actions={
        <Button variant="outline" onClick={() => navigate(`/projects/${id}/gaps`)}>
          Gaps ({projectGaps.data?.length ?? gaps.length})
        </Button>
      }
    >
      {objectives.length > 0 ? (
        <Card className="mb-4">
          <CardHeader className="pb-2">
            <CardTitle className="text-sm uppercase tracking-wide text-muted-foreground">
              Objectives for this chapter
            </CardTitle>
          </CardHeader>
          <CardContent>
            <ul className="space-y-1 text-sm">
              {objectives.map((objective, index) => {
                const isCovered = covered.includes(objective);
                return (
                  <li
                    key={index}
                    className={cn(
                      "flex items-start gap-2",
                      isCovered ? "text-muted-foreground line-through" : "text-foreground",
                    )}
                  >
                    <span aria-hidden>{isCovered ? "✓" : "○"}</span>
                    <span>{objective}</span>
                  </li>
                );
              })}
            </ul>
            {remaining.length > 0 && !done ? (
              <p className="mt-2 text-xs text-muted-foreground">
                {remaining.length} objective{remaining.length === 1 ? "" : "s"} left to
                cover.
              </p>
            ) : null}
          </CardContent>
        </Card>
      ) : null}

      {error ? <ErrorNote>{error}</ErrorNote> : null}

      {retrieved.length > 0 ? (
        <Card className="mb-4">
          <CardHeader className="pb-2">
            <CardTitle className="text-sm uppercase tracking-wide text-muted-foreground">
              Context the tutor is reading
            </CardTitle>
          </CardHeader>
          <CardContent>
            <ul className="space-y-1 text-xs text-muted-foreground">
              {retrieved.map((passage, index) => (
                <li key={index} className="flex items-center gap-2">
                  <span className="truncate">{passage.chapter_title}</span>
                  {passage.page_start ? (
                    <span className="shrink-0 tabular-nums">
                      p.{passage.page_start}–{passage.page_end}
                    </span>
                  ) : null}
                  <span className="shrink-0 tabular-nums opacity-70">
                    {(passage.score * 100).toFixed(0)}%
                  </span>
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
      ) : null}

      <Card>
        <CardContent className="space-y-4 pt-5">
          {bubbles.length === 0 && !streaming && !done ? (
            error ? <Button onClick={() => void runTurn(`/api/sessions/${sid}/socratic/start`, {})}>Retry first question</Button>
              : <Spinner label="Waiting for the first question…" />
          ) : null}

          {bubbles.map((bubble, index) => {
            if (bubble.kind === "task" && bubble.task) {
              return <TaskCard key={index} task={bubble.task} />;
            }
            if (bubble.kind === "check" && bubble.check) {
              return <VerdictCard key={index} check={bubble.check} />;
            }

            return (
              <div
                key={index}
                className={cn(
                  "flex",
                  bubble.role === "user" ? "justify-end" : "justify-start",
                )}
              >
                <div
                  className={cn(
                    "max-w-[85%] rounded-lg px-4 py-2.5 text-sm",
                    bubble.role === "user"
                      ? "bg-primary text-primary-foreground"
                      : "bg-secondary text-secondary-foreground",
                  )}
                >
                  {bubble.content || (streaming ? "…" : "")}
                </div>
              </div>
            );
          })}

          <div ref={bottomRef} />

          {done ? (
            <div className="rounded-md border border-border bg-muted/50 p-4">
              <p className="text-sm font-medium">Dialogue finished</p>
              {data.summary ? (
                <p className="mt-1 text-sm text-muted-foreground">{data.summary}</p>
              ) : null}
              {gaps.length > 0 ? (
                <div className="mt-3">
                  <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
                    Knowledge gaps recorded
                  </p>
                  <ul className="mt-1 list-inside list-disc text-sm text-muted-foreground">
                    {gaps.map((gap, index) => (
                      <li key={index}>{gap}</li>
                    ))}
                  </ul>
                </div>
              ) : null}
              <div className="mt-3 flex gap-2">
                <Button variant="outline" onClick={() => navigate(`/projects/${id}/gaps`)}>
                  Open gaps space
                </Button>
                <Button onClick={() => navigate(`/projects/${id}`)}>Back to project</Button>
              </div>
            </div>
          ) : bubbles.length > 0 ? (
            <div className="space-y-2 pt-2">
              <Textarea
                value={draft}
                onChange={(event) => setDraft(event.target.value)}
                placeholder="Answer in your own words…"
                disabled={streaming}
                onKeyDown={(event) => {
                  if (event.key === "Enter" && (event.metaKey || event.ctrlKey)) {
                    event.preventDefault();
                    void sendReply();
                  }
                }}
              />
              <div className="flex items-center justify-between">
                <span className="text-xs text-muted-foreground">
                  {streaming ? "Socrata is thinking…" : "Ctrl+Enter to send"}
                </span>
                <Button onClick={() => void sendReply()} disabled={streaming || !draft.trim()}>
                  Send
                </Button>
              </div>
            </div>
          ) : null}
        </CardContent>
      </Card>
    </Layout>
  );
}

/** An exercise the tutor set: worked in the box below like any answer. */
function TaskCard({ task }: { task: Task }) {
  return (
    <div className="rounded-lg border border-primary/40 bg-primary/5 p-4">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <p className="text-sm font-semibold">
          {task.title || "Exercise"}
        </p>
        {task.kind ? (
          <span className="rounded-full bg-primary/15 px-2 py-0.5 text-[11px] uppercase tracking-wide text-primary">
            {task.kind}
          </span>
        ) : null}
      </div>
      {task.prompt ? (
        <p className="mt-1.5 whitespace-pre-wrap text-sm">{task.prompt}</p>
      ) : null}
      <p className="mt-2 text-xs text-muted-foreground">
        Work it out below — the answer box is the same one you answer
        questions in.
      </p>
    </div>
  );
}

/** What the tutor made of the answer to the exercise. */
function VerdictCard({ check }: { check: Check }) {
  const verdict = check.verdict ?? "partial";
  const style =
    verdict === "pass"
      ? "border-emerald-300 bg-emerald-50 text-emerald-900 dark:border-emerald-800 dark:bg-emerald-950/40 dark:text-emerald-200"
      : verdict === "fail"
        ? "border-red-300 bg-red-50 text-red-900 dark:border-red-900 dark:bg-red-950/40 dark:text-red-200"
        : "border-amber-300 bg-amber-50 text-amber-900 dark:border-amber-800 dark:bg-amber-950/40 dark:text-amber-200";

  const label =
    verdict === "pass"
      ? "Exercise passed"
      : verdict === "fail"
        ? "Exercise not passed"
        : "Exercise partly there";

  return (
    <div className={cn("rounded-lg border p-3", style)}>
      <p className="text-sm font-semibold">{label}</p>
      {check.feedback ? (
        <p className="mt-1 text-sm">{check.feedback}</p>
      ) : null}
    </div>
  );
}
