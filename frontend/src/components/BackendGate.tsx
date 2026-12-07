import { useCallback, useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
import { Button } from "@/components/ui/button";
import {
  desktopBackendStatus,
  desktopRestartBackend,
  isDesktop,
  type BackendStatus,
} from "@/lib/desktop";

/**
 * Waits for the desktop backend before showing the app.
 *
 * The shell starts the backend as a child process, and a one-file build
 * unpacks a few hundred megabytes before it answers, which takes a while on
 * a cold disk.  Showing the screens before then would greet the user with
 * failed requests, so the app waits and says what it is waiting for.
 *
 * Nothing is waited for in the browser: there the API is the page's own
 * origin.
 */
export function BackendGate({ children }: { children: ReactNode }) {
  const desktop = isDesktop();

  const [status, setStatus] = useState<BackendStatus | null>(null);
  const [skipped, setSkipped] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  // A healthy backend answers the first question at once, and a splash that
  // only flickers is worse than none, so the panel appears only when the
  // wait is a real one.
  const [showWait, setShowWait] = useState(false);
  // Bumped when the user asks for a new attempt, which has to restart the
  // polling that stopped when the previous one failed.
  const [generation, setGeneration] = useState(0);
  const mounted = useRef(true);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  const waiting = desktop && !skipped && !status?.ready;

  // Ask again while the backend is starting, and stop once it answers or
  // the shell has given up on it.
  useEffect(() => {
    if (!waiting) return;

    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | undefined;

    const poll = async () => {
      const next = await desktopBackendStatus();
      if (cancelled || !mounted.current) return;

      // An older shell without the command answers null, and waiting on
      // that forever would be worse than showing the app.
      if (next === null) {
        setSkipped(true);
        return;
      }

      setStatus(next);

      if (!next.ready && !next.problem) {
        timer = setTimeout(poll, 700);
      }
    };

    void poll();

    return () => {
      cancelled = true;
      if (timer) clearTimeout(timer);
    };
  }, [waiting, generation]);

  // The seconds counter is what tells a user the app is working rather than
  // hung.
  useEffect(() => {
    if (!waiting) return;

    const timer = setInterval(() => setElapsed((seconds) => seconds + 1), 1000);
    return () => clearInterval(timer);
  }, [waiting]);

  useEffect(() => {
    if (!waiting) {
      setShowWait(false);
      return;
    }

    const timer = setTimeout(() => setShowWait(true), 250);
    return () => clearTimeout(timer);
  }, [waiting]);

  const retry = useCallback(async () => {
    setElapsed(0);
    setStatus(await desktopRestartBackend());
    setGeneration((count) => count + 1);
  }, []);

  if (!desktop || skipped) return <>{children}</>;
  if (status?.ready) return <>{children}</>;
  if (!showWait) return null;

  if (status?.problem) {
    return (
      <Broken
        problem={status.problem}
        status={status}
        onRetry={retry}
        onSkip={() => setSkipped(true)}
      />
    );
  }

  return (
    <Waiting
      title="Starting the backend"
      detail="The first start unpacks the backend, which takes a moment. This window closes by itself when it is ready."
      elapsed={elapsed}
      status={status ?? undefined}
      onSkip={elapsed >= 30 ? () => setSkipped(true) : undefined}
    />
  );
}

function Waiting({
  title,
  detail,
  elapsed,
  status,
  onSkip,
}: {
  title: string;
  detail: string;
  elapsed: number;
  status?: BackendStatus;
  onSkip?: () => void;
}) {
  // A start that is taking longer than usual is not hidden behind a
  // spinner: the log says what the backend is doing, and the user may go in
  // anyway and reach the settings.
  const slow = elapsed >= 30;

  return (
    <div className="flex min-h-screen items-center justify-center p-6">
      <div className="w-full max-w-md space-y-3 rounded-xl border border-border bg-card p-6 shadow-sm">
        <div className="flex items-center gap-3">
          <span className="h-4 w-4 animate-spin rounded-full border-2 border-muted-foreground/30 border-t-muted-foreground" />
          <h1 className="text-lg font-semibold tracking-tight">{title}</h1>
        </div>
        <p className="text-sm text-muted-foreground">{detail}</p>
        {elapsed > 4 ? (
          <p className="font-mono text-xs text-muted-foreground">
            waiting {elapsed}s
          </p>
        ) : null}

        {slow && status?.log_tail ? (
          <details className="rounded-md border border-border bg-muted/40 p-3">
            <summary className="cursor-pointer text-sm font-medium">
              What the backend is printing
            </summary>
            <pre className="mt-2 max-h-56 overflow-auto whitespace-pre-wrap break-all font-mono text-xs">
              {status.log_tail}
            </pre>
          </details>
        ) : null}

        {slow && onSkip ? (
          <Button size="sm" variant="outline" onClick={onSkip}>
            Continue anyway
          </Button>
        ) : null}
      </div>
    </div>
  );
}

function Broken({
  problem,
  status,
  onRetry,
  onSkip,
}: {
  problem: string;
  status: BackendStatus;
  onRetry: () => void;
  onSkip: () => void;
}) {
  return (
    <div className="flex min-h-screen items-center justify-center p-6">
      <div className="w-full max-w-2xl space-y-4 rounded-xl border border-border bg-card p-6 shadow-sm">
        <h1 className="text-lg font-semibold tracking-tight">
          The backend did not start
        </h1>
        <p className="text-sm text-muted-foreground">{problem}</p>

        <div className="flex flex-wrap gap-2">
          <Button size="sm" onClick={onRetry}>
            Try again
          </Button>
          <Button size="sm" variant="outline" onClick={onSkip}>
            Continue anyway
          </Button>
        </div>

        <dl className="space-y-1 text-xs">
          <div className="flex gap-2">
            <dt className="w-24 shrink-0 text-muted-foreground">Data</dt>
            <dd className="break-all font-mono">{status.data_dir || "—"}</dd>
          </div>
          <div className="flex gap-2">
            <dt className="w-24 shrink-0 text-muted-foreground">Log</dt>
            <dd className="break-all font-mono">{status.log_path || "—"}</dd>
          </div>
        </dl>

        {status.log_tail ? (
          <details className="rounded-md border border-border bg-muted/40 p-3">
            <summary className="cursor-pointer text-sm font-medium">
              What the backend printed
            </summary>
            <pre className="mt-2 max-h-64 overflow-auto whitespace-pre-wrap break-all font-mono text-xs">
              {status.log_tail}
            </pre>
          </details>
        ) : null}

        <p className="text-xs text-muted-foreground">
          If the backend runs somewhere else, set its address in Settings and
          continue anyway.
        </p>
      </div>
    </div>
  );
}
