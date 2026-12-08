import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "@/api/client";
import { Layout, ErrorNote, Spinner } from "@/components/Layout";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

/** A short, human way to say when something last happened. */
function when(iso: string | null): string {
  if (!iso) return "not yet";
  const then = new Date(iso);
  const days = Math.floor((Date.now() - then.getTime()) / 86_400_000);
  if (days <= 0) return "today";
  if (days === 1) return "yesterday";
  if (days < 7) return `${days} days ago`;
  return then.toLocaleDateString();
}

/** A number with a bar under it, for "x of y". */
function Stat({
  label,
  value,
  detail,
  fraction,
}: {
  label: string;
  value: string | number;
  detail?: string;
  fraction?: number;
}) {
  return (
    <Card>
      <CardContent className="space-y-2 py-4">
        <p className="text-xs uppercase tracking-wide text-muted-foreground">
          {label}
        </p>
        <p className="text-2xl font-semibold tabular-nums">{value}</p>
        {detail ? (
          <p className="text-xs text-muted-foreground">{detail}</p>
        ) : null}
        {fraction !== undefined ? (
          <div className="h-1.5 overflow-hidden rounded-full bg-muted">
            <div
              className="h-full rounded-full bg-primary transition-[width]"
              style={{ width: `${Math.min(100, Math.max(0, fraction * 100))}%` }}
            />
          </div>
        ) : null}
      </CardContent>
    </Card>
  );
}

export function ProgressPage() {
  const progress = useQuery({
    queryKey: ["progress"],
    queryFn: api.getProgress,
  });

  const data = progress.data;
  const totals = data?.totals;
  const most = Math.max(1, ...(data?.activity ?? []).map((day) => day.count));

  return (
    <Layout
      title="Progress"
      subtitle="What you have read, what you have shown you understand, and what is still open."
      back={{ to: "/", label: "Library" }}
    >
      {progress.isLoading ? <Spinner label="Counting…" /> : null}
      {progress.isError ? (
        <ErrorNote>{(progress.error as Error).message}</ErrorNote>
      ) : null}

      {totals && totals.projects === 0 ? (
        <Card>
          <CardContent className="py-10 text-center text-sm text-muted-foreground">
            Nothing read yet. Add a PDF on the library screen and the numbers
            start here.
          </CardContent>
        </Card>
      ) : null}

      {totals && totals.projects > 0 ? (
        <div className="space-y-6">
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
            <Stat
              label="Objectives"
              value={`${totals.objectives_covered} / ${totals.objectives_total}`}
              detail="demonstrated in dialogue"
              fraction={
                totals.objectives_total
                  ? totals.objectives_covered / totals.objectives_total
                  : 0
              }
            />
            <Stat
              label="Chapters finished"
              value={`${totals.chapters_done} / ${totals.chapters}`}
              detail="every objective covered"
              fraction={totals.chapters ? totals.chapters_done / totals.chapters : 0}
            />
            <Stat
              label="Exercises"
              value={
                totals.exercises
                  ? `${totals.exercises_passed} / ${totals.exercises}`
                  : "—"
              }
              detail={
                totals.exercises
                  ? "passed when checked"
                  : "set when a chapter calls for practice"
              }
            />
            <Stat
              label="Open gaps"
              value={totals.gaps_open}
              detail={`${totals.gaps_resolved} resolved`}
            />
            <Stat
              label="Study streak"
              value={`${totals.streak_days} ${totals.streak_days === 1 ? "day" : "days"}`}
              detail={`${totals.study_days} days with work in the last ${data.activity.length}`}
            />
          </div>

          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="text-sm uppercase tracking-wide text-muted-foreground">
                Last {data.activity.length} days
              </CardTitle>
            </CardHeader>
            <CardContent>
              <div className="flex items-end gap-1.5">
                {data.activity.map((day) => (
                  <div
                    key={day.date}
                    className="flex-1"
                    title={`${day.date}: ${day.count}`}
                  >
                    <div
                      className={
                        day.count > 0
                          ? "w-full rounded-sm bg-primary"
                          : "w-full rounded-sm bg-muted"
                      }
                      style={{ height: `${Math.max(4, (day.count / most) * 64)}px` }}
                    />
                  </div>
                ))}
              </div>
              <div className="mt-1 flex justify-between text-[11px] text-muted-foreground">
                <span>{data.activity[0]?.date}</span>
                <span>{data.activity[data.activity.length - 1]?.date}</span>
              </div>
              <p className="mt-2 text-xs text-muted-foreground">
                {totals.sessions} dialogue{sessions(totals.sessions)}
                {totals.sessions_completed
                  ? `, ${totals.sessions_completed} finished`
                  : ""}
                .
              </p>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>By document</CardTitle>
            </CardHeader>
            <CardContent className="space-y-3">
              {data.projects.map((project) => {
                const fraction = project.objectives_total
                  ? project.objectives_covered / project.objectives_total
                  : 0;
                return (
                  <div
                    key={project.id}
                    className="rounded-md border border-border px-3 py-2.5"
                  >
                    <div className="flex flex-wrap items-baseline justify-between gap-2">
                      <Link
                        to={`/projects/${project.id}`}
                        className="font-medium hover:underline"
                      >
                        {project.title}
                      </Link>
                      <span className="text-xs text-muted-foreground">
                        last studied {when(project.last_studied)}
                      </span>
                    </div>

                    <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-muted">
                      <div
                        className="h-full rounded-full bg-primary"
                        style={{ width: `${Math.min(100, fraction * 100)}%` }}
                      />
                    </div>

                    <div className="mt-1.5 flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
                      <span>
                        {project.objectives_covered} / {project.objectives_total}{" "}
                        objectives
                      </span>
                      <span>
                        {project.chapters_done} / {project.chapters} chapters
                        finished
                      </span>
                      <span>
                        {project.sessions_completed} of {project.sessions}{" "}
                        dialogues finished
                      </span>
                      <span>
                        {project.exercises_passed} / {project.exercises}{" "}
                        exercises passed
                      </span>
                      <span
                        className={
                          project.gaps_open > 0
                            ? "text-amber-700 dark:text-amber-400"
                            : undefined
                        }
                      >
                        {project.gaps_open} open gap
                        {project.gaps_open === 1 ? "" : "s"}
                      </span>
                    </div>
                  </div>
                );
              })}
            </CardContent>
          </Card>
        </div>
      ) : null}
    </Layout>
  );
}

function sessions(count: number): string {
  return count === 1 ? "" : "s";
}
