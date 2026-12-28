import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/api/client";
import type { RuntimeProgress } from "@/api/types";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { FolderPicker } from "@/components/FolderPicker";

const BUILD_KEY = "socrata-runtime-build";

function readBuild(): string {
  try {
    return window.localStorage.getItem(BUILD_KEY) ?? "";
  } catch {
    return "";
  }
}

function storeBuild(build: string) {
  try {
    window.localStorage.setItem(BUILD_KEY, build);
  } catch {
    /* storage may be unavailable */
  }
}

/**
 * The extraction libraries.
 *
 * The app ships without torch, because the CUDA build is several
 * gigabytes.  It is downloaded here, into a folder the user may choose —
 * the drives hold different amounts, and not everyone wants three
 * gigabytes on C:.
 *
 * Each build gets a folder of its own, so switching between them is a
 * switch, not a download, and nothing has to be written over the copy that
 * is in use.
 */
export function RuntimeLibraries() {
  const queryClient = useQueryClient();
  const [build, setBuild] = useState(readBuild);
  const [note, setNote] = useState("");
  const [failed, setFailed] = useState(false);
  const [location, setLocation] = useState("");
  const [choosing, setChoosing] = useState(false);

  const runtime = useQuery({
    queryKey: ["runtime", build],
    queryFn: () => api.getRuntime(build),
  });

  const install = useMutation({
    mutationFn: (id: string) => api.installRuntime(id),
    onSuccess: async (result) => {
      setFailed(false);
      setNote(result.detail);
      storeBuild(result.build);
      await queryClient.invalidateQueries({ queryKey: ["runtime"] });
    },
    onError: (error) => {
      setFailed(true);
      setNote((error as Error).message);
    },
  });

  const remove = useMutation({
    mutationFn: () => api.removeRuntime(),
    onSuccess: async (result) => {
      setFailed(false);
      setNote(result.detail);
      await queryClient.invalidateQueries({ queryKey: ["runtime"] });
    },
    onError: (error) => {
      setFailed(true);
      setNote((error as Error).message);
    },
  });

  const checkNetwork = useMutation({
    mutationFn: api.checkDownloadSources,
  });

  const saveLocation = useMutation({
    mutationFn: (path: string) => api.setRuntimeLocation(path),
    onSuccess: async (result) => {
      setChoosing(false);
      setFailed(false);
      setNote(
        `The libraries will be installed in ${result.path}. Anything already ` +
          "installed in the old folder is left there; remove it yourself if " +
          "you want the space back.",
      );
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["runtime"] }),
        queryClient.invalidateQueries({ queryKey: ["capabilities"] }),
      ]);
    },
    onError: (error) => {
      setFailed(true);
      setNote((error as Error).message);
    },
  });

  const status = runtime.data?.status;
  const builds = runtime.data?.builds ?? [];
  const folder = runtime.data?.location;
  const busy = install.isPending || remove.isPending || saveLocation.isPending;

  // The backend remembers the build that was picked last, so a restart does
  // not put the list back on CPU while a CUDA build is the one in use.
  useEffect(() => {
    if (!build && status?.selected_build) {
      setBuild(status.selected_build);
    }
  }, [build, status?.selected_build]);

  // The folder field starts at the one in use, and follows it when the
  // backend reports a change.
  useEffect(() => {
    if (folder?.path && !choosing) setLocation(folder.path);
  }, [folder?.path, choosing]);

  const live = useInstallProgress(install.isPending);

  const selected = builds.find((option) => option.id === build);
  const downloaded = status?.installed_builds ?? [];
  const alreadyHere = downloaded.includes(build);
  const inUse = status?.installed_build === build;

  // A backend that predates the location setting answers 404 to half of
  // this screen, which is baffling unless it is said out loud.
  const stale =
    (runtime.isError && (runtime.error as Error).message === "Not Found") ||
    (runtime.isSuccess && Boolean(runtime.data) && !runtime.data?.location);

  return (
    <Card>
      <CardHeader>
        <CardTitle>Extraction libraries</CardTitle>
      </CardHeader>
      <CardContent className="space-y-4">
        {stale ? (
          <p className="text-sm text-red-600 dark:text-red-400">
            This backend is older than this screen, so it has no settings for
            the libraries' folder or for a build that is already downloaded.
            Rebuild the backend binary (see “Building a release” in the README)
            and install the app again.
          </p>
        ) : null}

        {runtime.isPending ? (
          <p className="text-sm text-muted-foreground">Checking…</p>
        ) : null}

        {runtime.isError && !stale ? (
          <p className="text-sm text-red-600 dark:text-red-400">
            {(runtime.error as Error).message}
          </p>
        ) : null}

        {status ? (
          <>
            <div className="flex flex-wrap items-center gap-2 text-sm">
              <span
                className={
                  status.torch_available
                    ? "rounded-full bg-emerald-100 px-2 py-0.5 text-xs text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300"
                    : "rounded-full bg-amber-100 px-2 py-0.5 text-xs text-amber-800 dark:bg-amber-950 dark:text-amber-300"
                }
              >
                {status.torch_available ? "Installed" : "Not installed"}
              </span>
              {status.torch_available ? (
                <>
                  <span className="text-muted-foreground">
                    {status.installed_build} · torch {status.torch_version}
                  </span>
                  {status.cuda_available ? (
                    <span className="text-muted-foreground">
                      · CUDA {status.torch_cuda} ·{" "}
                      {status.cuda_devices.join(", ")}
                    </span>
                  ) : (
                    <span className="text-muted-foreground">
                      · no CUDA device
                    </span>
                  )}
                </>
              ) : null}
            </div>

            {status.detail ? (
              <p className="text-sm text-muted-foreground">{status.detail}</p>
            ) : null}

            {downloaded.length > 1 || (downloaded.length === 1 && !inUse) ? (
              <p className="text-xs text-muted-foreground">
                Downloaded already: {downloaded.join(", ")}. Switching between
                them needs no download.
              </p>
            ) : null}

            <div className="space-y-1.5">
              <label className="text-sm font-medium" htmlFor="runtime-build">
                Build
              </label>
              <select
                id="runtime-build"
                className="h-9 w-full rounded-md border border-input bg-background px-3 py-1 text-sm"
                value={build}
                onChange={(event) => {
                  setBuild(event.target.value);
                  storeBuild(event.target.value);
                }}
                disabled={busy}
              >
                {builds.map((option) => (
                  <option key={option.id} value={option.id}>
                    {option.label}
                    {option.id === status.installed_build ? " — in use" : ""}
                    {option.id !== status.installed_build &&
                    downloaded.includes(option.id)
                      ? " — downloaded"
                      : ""}
                  </option>
                ))}
              </select>
              {selected ? (
                <p className="text-xs text-muted-foreground">
                  {selected.detail}
                </p>
              ) : null}
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <Button
                size="sm"
                onClick={() => install.mutate(build)}
                disabled={busy || inUse}
              >
                {install.isPending
                  ? "Working…"
                  : inUse
                    ? "In use"
                    : alreadyHere
                      ? "Switch to this build"
                      : status.torch_available
                        ? "Switch to this build"
                        : "Install"}
              </Button>

              {status.torch_available || downloaded.length > 0 ? (
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => remove.mutate()}
                  disabled={busy}
                >
                  Remove all builds
                </Button>
              ) : null}

              <Button
                size="sm"
                variant="ghost"
                onClick={() => checkNetwork.mutate()}
                disabled={checkNetwork.isPending}
              >
                {checkNetwork.isPending
                  ? "Testing…"
                  : "Test the connection"}
              </Button>
            </div>

            {checkNetwork.data ? (
              <div className="space-y-1.5 rounded-md border border-border bg-muted/40 p-3 text-xs">
                <p className="font-medium">{checkNetwork.data.summary}</p>
                <ul className="space-y-1">
                  {checkNetwork.data.sources.map((source) => (
                    <li key={source.url}>
                      <span
                        className={
                          source.ok
                            ? "text-emerald-700 dark:text-emerald-400"
                            : "text-red-600 dark:text-red-400"
                        }
                      >
                        {source.ok ? "✓" : "✕"} {source.label}
                      </span>{" "}
                      <span className="text-muted-foreground">
                        ({source.host})
                      </span>
                      {!source.ok ? (
                        <ul className="ml-4 text-muted-foreground">
                          {source.steps.map((step) => (
                            <li key={step.step}>
                              {step.ok ? "·" : "✕"} {step.step}: {step.detail}
                            </li>
                          ))}
                        </ul>
                      ) : null}
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}

            {checkNetwork.isError ? (
              <p className="text-sm text-red-600 dark:text-red-400">
                {(checkNetwork.error as Error).message}
              </p>
            ) : null}

            {alreadyHere && !inUse ? (
              <p className="text-xs text-muted-foreground">
                {build} is already downloaded, so this only points Socrata at
                it. Restart the app afterwards.
              </p>
            ) : null}

            {live}

            {note ? (
              <div
                className={
                  failed
                    ? "rounded-md border border-red-200 bg-red-50 p-3 text-sm text-red-800 dark:border-red-900 dark:bg-red-950/40 dark:text-red-300"
                    : "rounded-md border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-800 dark:border-emerald-900 dark:bg-emerald-950/40 dark:text-emerald-300"
                }
              >
                <p className="whitespace-pre-wrap">{note}</p>
              </div>
            ) : null}

            <div className="space-y-2 border-t border-border pt-4">
              <p className="text-sm font-medium">Where they are stored</p>
              <p className="break-all font-mono text-xs text-muted-foreground">
                {folder?.path ?? "—"}
              </p>

              {folder?.from_environment ? (
                <p className="text-xs text-muted-foreground">
                  This folder is fixed by SOCRATA_LIBRARY_DIR, so it cannot be
                  changed here.
                </p>
              ) : choosing ? (
                <div className="space-y-2">
                  <FolderPicker
                    id="runtime-location"
                    label="Folder"
                    value={location}
                    onChange={setLocation}
                    placeholder="D:\Socrata\runtime"
                    hint="A folder of its own is best. CUDA builds need several gigabytes."
                  />
                  <div className="flex flex-wrap gap-2">
                    <Button
                      size="sm"
                      disabled={saveLocation.isPending || !location}
                      onClick={() => saveLocation.mutate(location)}
                    >
                      Use this folder
                    </Button>
                    <Button
                      size="sm"
                      variant="ghost"
                      onClick={() => {
                        setChoosing(false);
                        setLocation(folder?.path ?? "");
                      }}
                    >
                      Cancel
                    </Button>
                  </div>
                </div>
              ) : (
                <div className="flex flex-wrap gap-2">
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => setChoosing(true)}
                  >
                    Change folder…
                  </Button>
                  {folder?.custom ? (
                    <Button
                      size="sm"
                      variant="ghost"
                      disabled={saveLocation.isPending}
                      onClick={() => saveLocation.mutate("")}
                    >
                      Back to the default
                    </Button>
                  ) : null}
                </div>
              )}

              {folder && !folder.writable ? (
                <p className="text-sm text-red-600 dark:text-red-400">
                  That folder cannot be written to, so a download would fail.
                  Choose another one.
                </p>
              ) : null}

              <p className="text-xs text-muted-foreground">
                Changing the folder affects the next download. Builds already
                installed stay where they are and keep working until you remove
                them.
              </p>
            </div>
          </>
        ) : null}

        {runtime.isSuccess && !status && !stale ? (
          <p className="text-sm text-muted-foreground">
            The backend did not report anything about the libraries.
          </p>
        ) : null}

        <details className="text-xs text-muted-foreground">
          <summary className="cursor-pointer font-medium">
            The model weights are stored separately
          </summary>
          <p className="mt-1">
            The extraction models (Docling, MinerU) are downloaded on first use
            into their own cache. Point <code>EXTRACTOR_MODEL_PATH</code> at a
            folder on any drive in the extractor settings to put them
            elsewhere.
          </p>
        </details>
      </CardContent>
    </Card>
  );
}

/** The bar shown while a build is being fetched. */
function useInstallProgress(active: boolean) {
  const [state, setState] = useState<RuntimeProgress | null>(null);
  const [speed, setSpeed] = useState(0);
  const sample = useRef<{ at: number; bytes: number; key: string } | null>(null);

  useEffect(() => {
    if (!active) {
      setState(null);
      setSpeed(0);
      sample.current = null;
      return;
    }

    let cancelled = false;

    const tick = async () => {
      try {
        const next = await api.getRuntimeProgress();
        if (cancelled) return;

        setState(next);

        if (!next.active || next.phase !== "downloading") {
          sample.current = null;
          setSpeed(0);
          return;
        }

        // The speed is the change between two samples of the same file.
        const key = `${next.build ?? ""}:${next.package ?? ""}`;
        const now = Date.now();
        const done = next.downloaded ?? 0;
        const last = sample.current;

        if (last && last.key === key && now - last.at >= 300) {
          setSpeed(Math.max(0, ((done - last.bytes) * 1000) / (now - last.at)));
          sample.current = { at: now, bytes: done, key };
        } else if (!last || last.key !== key) {
          sample.current = { at: now, bytes: done, key };
        }
      } catch {
        /* the install may already have finished */
      }
    };

    void tick();
    const timer = setInterval(tick, 500);

    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, [active]);

  if (!active) return null;

  const phase = state?.phase ?? "starting";
  const done = state?.downloaded ?? 0;
  const total = state?.total ?? 0;
  const percent = total > 0 ? Math.min(100, (done / total) * 100) : 0;

  const labels: Record<string, string> = {
    starting: "Getting ready…",
    resolving: "Finding the right wheels…",
    downloading: `Downloading ${state?.package ?? "the libraries"}`,
    unpacking: `Unpacking ${state?.package ?? "the libraries"}`,
    finishing: "Finishing up…",
    switching: "Switching to the build that is already downloaded…",
    done: "Done",
  };

  return (
    <div className="space-y-1.5">
      <div className="flex flex-wrap items-baseline justify-between gap-2 text-xs">
        <span className="text-muted-foreground">
          {labels[phase] ?? "Working…"}
        </span>
        <span className="font-mono text-muted-foreground">
          {total > 0
            ? `${size(done)} / ${size(total)} · ${percent.toFixed(0)}%`
            : size(done)}
          {speed > 0 ? ` · ${size(speed)}/s` : ""}
        </span>
      </div>
      <div className="h-2 overflow-hidden rounded-full bg-muted">
        <div
          className={
            total > 0
              ? "h-full rounded-full bg-emerald-500 transition-[width] duration-300"
              : "h-full w-1/3 animate-pulse rounded-full bg-emerald-500/70"
          }
          style={total > 0 ? { width: `${percent}%` } : undefined}
        />
      </div>
      {phase === "unpacking" ? (
        <p className="text-xs text-muted-foreground">
          Unpacking writes to disk and takes as long as the disk does; the bar
          cannot tell how far along it is.
        </p>
      ) : null}
    </div>
  );
}

function size(bytes: number): string {
  if (!bytes) return "0 MB";
  if (bytes >= 1e9) return `${(bytes / 1e9).toFixed(2)} GB`;
  if (bytes >= 1e6) return `${(bytes / 1e6).toFixed(1)} MB`;
  return `${(bytes / 1e3).toFixed(0)} kB`;
}
