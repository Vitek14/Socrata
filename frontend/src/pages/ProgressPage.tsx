import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { ArrowUpRight, BookOpen, CheckCheck, Flame, MessagesSquare, Target } from "lucide-react";
import { api } from "@/api/client";
import type { ProgressSummary } from "@/api/types";
import { Layout, ErrorNote, Spinner } from "@/components/Layout";
import { Card } from "@/components/ui/card";
import { cn } from "@/lib/utils";

function percent(n: number, total: number) {
  return total ? Math.round((100 * n) / total) : 0;
}

const date = new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric", timeZone: "UTC" });

function Activity({ activity, totals }: ProgressSummary) {
  const peak = Math.max(1, ...activity.map(day => day.count));
  const answers = activity.reduce((sum, day) => sum + day.count, 0);
  return (
    <Card className="min-w-0 p-5 sm:p-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="font-semibold">Daily practice</h2>
          <p className="mt-1 text-xs text-muted-foreground">
            {answers} {answers === 1 ? "answer" : "answers"} · active on {totals.study_days} of the last {activity.length} days · UTC
          </p>
        </div>
        <span className="inline-flex items-center gap-1.5 rounded-full bg-primary/10 px-3 py-1 text-xs font-medium text-primary">
          <Flame className="size-4" /> {totals.streak_days}-day streak
        </span>
      </div>
      <div className="mt-6 flex justify-between gap-1 sm:gap-2" role="list" aria-label="Student answers by day">
        {activity.map(({ date: day, count }, i) => {
          const today = i === activity.length - 1;
          const label = `${date.format(new Date(day))}: ${count} ${count === 1 ? "answer" : "answers"}`;
          return (
            <div key={day} role="listitem" aria-label={label} title={label} className="min-w-0 flex-1 text-center text-[11px] tabular-nums">
              <div className="relative flex h-28 flex-col justify-end rounded-t bg-muted/50">
                {count > 0 && <span className="mb-1 font-medium">{count}</span>}
                <div className={cn("mx-auto w-full max-w-10 rounded-t", today ? "bg-primary" : count ? "bg-teal-700/80 dark:bg-teal-400/75" : "bg-border")}
                  style={{ height: count ? `${Math.max(4, (count / peak) * 78)}%` : 2 }} />
              </div>
              <p className={cn("mt-2 text-muted-foreground", today && "font-bold text-primary")}>{Number(day.slice(-2))}</p>
            </div>
          );
        })}
      </div>
      {!answers && <p className="mt-4 text-xs text-muted-foreground">Answer a tutor question to start your streak.</p>}
    </Card>
  );
}

function Dashboard({ data }: { data: ProgressSummary }) {
  const { totals: t, projects } = data;
  const [gapsOnly, setGapsOnly] = useState(false);
  const coverage = percent(t.objectives_covered, t.objectives_total);
  const visible = projects.filter(project => !gapsOnly || project.gaps_open > 0);
  const stats = [
    { icon: BookOpen, name: "Chapters finished", n: t.chapters_done, total: t.chapters, hint: "In current plans" },
    { icon: MessagesSquare, name: "Sessions complete", n: t.sessions_completed, total: t.sessions, hint: "Of all sessions started" },
    { icon: CheckCheck, name: "Exercises passed", n: t.exercises_passed, total: t.exercises, hint: "Of all exercises set" },
    { icon: Target, name: "Open gaps", n: t.gaps_open, total: null, hint: `${t.gaps_resolved} resolved` },
  ];
  return (
    <div className="space-y-5">
      <section className="grid gap-4 lg:grid-cols-[2fr_3fr]">
        <Card className="flex flex-col justify-between gap-7 overflow-hidden bg-gradient-to-br from-primary/10 via-card to-card p-6">
          <h2 className="font-semibold">Learning objectives</h2>
          <div className="flex flex-wrap items-center gap-5">
            <div className="relative grid size-32 shrink-0 place-items-center">
              <svg viewBox="0 0 100 100" aria-hidden="true" className="absolute inset-0 -rotate-90 fill-none stroke-[8]">
                <circle cx="50" cy="50" r="44" className="stroke-secondary" />
                {coverage > 0 && <circle cx="50" cy="50" r="44" pathLength="100" strokeDasharray={`${coverage} 100`} strokeLinecap="round" className="stroke-primary" />}
              </svg>
              <span className="text-3xl font-semibold tracking-tight">{t.objectives_total ? `${coverage}%` : "—"}</span>
            </div>
            <div className="min-w-32 flex-1">
              <p className="text-xl font-semibold tabular-nums">{t.objectives_covered} of {t.objectives_total}</p>
              <p className="mt-1 text-sm text-muted-foreground">demonstrated in dialogue</p>
            </div>
          </div>
          <p className="text-xs leading-relaxed text-muted-foreground">{t.objectives_total ? "Based on current plans. Finishing a session alone doesn’t count as demonstrating an objective." : "Create a study plan to see your objectives here."}</p>
        </Card>
        <Activity {...data} />
      </section>
      <section className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        {stats.map(({ icon: Icon, name, n, total, hint }) => (
          <Card key={name} className="p-4 sm:p-5">
            <h2 className="flex items-center gap-2 text-sm font-medium"><Icon className="size-4 shrink-0 text-muted-foreground" />{name}</h2>
            <p className="mt-3 text-2xl font-semibold tabular-nums">{n}{total !== null && <span className="text-base font-normal text-muted-foreground"> / {total}</span>}</p>
            <p className="mt-1 text-xs text-muted-foreground">{hint}</p>
          </Card>
        ))}
      </section>
      <section className="pt-4">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-lg font-semibold">Your projects <span className="text-sm font-normal text-muted-foreground">({visible.length})</span></h2>
          <label className="flex items-center gap-2 text-sm"><input className="accent-primary" type="checkbox" checked={gapsOnly} onChange={e => setGapsOnly(e.target.checked)} />With open gaps</label>
        </div>
        <Card className="divide-y">
          {!visible.length && <p className="p-6 text-sm text-muted-foreground">No open gaps to review.</p>}
          {visible.map(p => (
            <div key={p.id} className="grid items-center gap-4 p-5 sm:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)_8rem]">
              <div>
                <Link to={`/projects/${p.id}`} className="break-words font-medium hover:underline">{p.title} <ArrowUpRight className="inline size-4 text-muted-foreground" /></Link>
                <p className="mt-1 text-xs text-muted-foreground">
                  {p.last_studied ? `Last studied ${date.format(new Date(p.last_studied))}` : "Not started"}
                  {p.chapters > 0 && ` · ${p.chapters_done}/${p.chapters} ${p.chapters === 1 ? "chapter" : "chapters"}`}
                  {p.exercises > 0 && ` · ${p.exercises_passed}/${p.exercises} ${p.exercises === 1 ? "exercise" : "exercises"} passed`}
                </p>
              </div>
              <div>
                <div className="flex justify-between gap-2 text-xs text-muted-foreground"><span>Objectives</span><span>{p.objectives_total ? `${p.objectives_covered} / ${p.objectives_total}` : "Not set"}</span></div>
                <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-muted"><div className="h-full rounded-full bg-teal-700 dark:bg-teal-400" style={{ width: `${percent(p.objectives_covered, p.objectives_total)}%` }} /></div>
              </div>
              <Link to={`/projects/${p.id}/gaps`} className={cn("text-sm hover:underline sm:text-right", p.gaps_open ? "font-medium text-primary" : "text-muted-foreground")}>{p.gaps_open ? `Review ${p.gaps_open} gap${p.gaps_open === 1 ? "" : "s"}` : "No open gaps"}</Link>
            </div>
          ))}
        </Card>
      </section>
    </div>
  );
}

export function ProgressPage() {
  const progress = useQuery({ queryKey: ["progress"], queryFn: api.getProgress });
  return (
    <Layout title="Progress" back={{ to: "/", label: "Library" }}>
      {progress.isLoading ? <Spinner label="Loading progress…" /> : progress.isError ? <ErrorNote>{progress.error.message}</ErrorNote>
        : progress.data?.projects.length ? <Dashboard data={progress.data} /> : (
          <Card className="space-y-3 p-12 text-center">
            <BookOpen className="mx-auto size-8 text-primary" />
            <h2 className="text-lg font-medium">Your study history starts here</h2>
            <p className="text-sm text-muted-foreground">Start with a PDF or a topic. Your answers, objectives and gaps will appear here.</p>
            <Link to="/" className="inline-block text-sm font-medium text-primary underline">Create a project</Link>
          </Card>
        )}
    </Layout>
  );
}
