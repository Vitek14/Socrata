import { Link } from "react-router-dom";
import type { ReactNode } from "react";
import { Moon, Sun } from "lucide-react";
import { cn } from "@/lib/utils";
import { useAppearanceStore } from "@/stores/appearance";
import { Button } from "@/components/ui/button";

export function Layout({
  title,
  subtitle,
  actions,
  children,
  back,
}: {
  title: string;
  subtitle?: ReactNode;
  actions?: ReactNode;
  children: ReactNode;
  back?: { to: string; label: string };
}) {
  return (
    <div className="mx-auto w-full max-w-6xl px-5 py-8">
      <header className="mb-7 flex flex-wrap items-start justify-between gap-4">
        <div>
          {back ? (
            <Link
              to={back.to}
              className="mb-2 inline-block text-xs text-muted-foreground hover:text-foreground"
            >
              ← {back.label}
            </Link>
          ) : null}
          <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
          {subtitle ? (
            <div className="mt-1 text-sm text-muted-foreground">{subtitle}</div>
          ) : null}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {actions}
          <ThemeToggle />
        </div>
      </header>
      {children}
    </div>
  );
}

/** Flip between light and dark, keeping "system" out of the way. */
export function ThemeToggle() {
  const theme = useAppearanceStore((state) => state.theme);
  const setTheme = useAppearanceStore((state) => state.setTheme);

  const dark =
    theme === "dark" ||
    (theme === "system" &&
      typeof window !== "undefined" &&
      window.matchMedia?.("(prefers-color-scheme: dark)").matches);

  return (
    <Button
      variant="ghost"
      size="icon"
      title={dark ? "Switch to light mode (T)" : "Switch to dark mode (T)"}
      aria-label={dark ? "Switch to light mode" : "Switch to dark mode"}
      onClick={() => setTheme(dark ? "light" : "dark")}
    >
      {dark ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
    </Button>
  );
}

export function StatusBadge({ status }: { status: string }) {
  const variant =
    status === "ready"
      ? "success"
      : status === "failed"
        ? "destructive"
        : status === "sleeping"
          ? "secondary"
          : "warning";
  const label =
    status === "parsing"
      ? "Parsing…"
      : status === "ready"
        ? "Ready"
        : status === "sleeping"
          ? "Sleeping"
          : "Failed";
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-medium",
        variant === "success" &&
          "bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300",
        variant === "destructive" &&
          "bg-red-100 text-red-800 dark:bg-red-950 dark:text-red-300",
        variant === "warning" &&
          "bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300",
        variant === "secondary" && "bg-secondary text-secondary-foreground",
      )}
    >
      {label}
    </span>
  );
}

export function ErrorNote({ children }: { children: ReactNode }) {
  if (!children) return null;
  return (
    <div className="rounded-md border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800 dark:border-red-900 dark:bg-red-950/40 dark:text-red-300">
      {children}
    </div>
  );
}

export function Spinner({ label }: { label?: string }) {
  return (
    <div className="flex items-center gap-2 text-sm text-muted-foreground">
      <span className="h-3.5 w-3.5 animate-spin rounded-full border-2 border-muted-foreground/30 border-t-muted-foreground" />
      {label ?? "Loading…"}
    </div>
  );
}
