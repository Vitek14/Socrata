import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/api/client";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

/**
 * The extraction libraries.
 *
 * The app ships without torch, because the CUDA build is several
 * gigabytes.  It is downloaded here into the app's own folder, so nothing
 * is installed system-wide.
 */
export function RuntimeLibraries() {
  const queryClient = useQueryClient();
  const [build, setBuild] = useState("cpu");
  const [note, setNote] = useState("");

  const runtime = useQuery({
    queryKey: ["runtime"],
    queryFn: api.getRuntime,
  });

  const install = useMutation({
    mutationFn: (id: string) => api.installRuntime(id),
    onSuccess: async (result) => {
      setNote(result.detail);
      await queryClient.invalidateQueries({ queryKey: ["runtime"] });
    },
    onError: (error) => setNote((error as Error).message),
  });

  const remove = useMutation({
    mutationFn: () => api.removeRuntime(),
    onSuccess: async (result) => {
      setNote(result.detail);
      await queryClient.invalidateQueries({ queryKey: ["runtime"] });
    },
    onError: (error) => setNote((error as Error).message),
  });

  const status = runtime.data?.status;
  const builds = runtime.data?.builds ?? [];
  const busy = install.isPending || remove.isPending;

  const selected = builds.find((option) => option.id === build);

  return (
    <Card>
      <CardHeader>
        <CardTitle>Extraction libraries</CardTitle>
      </CardHeader>
      <CardContent className="space-y-4">
        {runtime.isPending ? (
          <p className="text-sm text-muted-foreground">Checking…</p>
        ) : null}

        {runtime.isError ? (
          <p className="text-sm text-red-600">
            {(runtime.error as Error).message}
          </p>
        ) : null}

        {status ? (
          <>
            <div className="flex flex-wrap items-center gap-2 text-sm">
              <span
                className={
                  status.torch_available
                    ? "rounded-full bg-emerald-950 px-2 py-0.5 text-xs text-emerald-300"
                    : "rounded-full bg-amber-950 px-2 py-0.5 text-xs text-amber-300"
                }
              >
                {status.torch_available
                  ? "Installed"
                  : "Not installed"}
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
                  ) : null}
                </>
              ) : null}
            </div>

            {status.detail ? (
              <p className="text-sm text-muted-foreground">{status.detail}</p>
            ) : null}

            {status.library_dir ? (
              <p className="break-all text-xs text-muted-foreground">
                Installed in {status.library_dir}
              </p>
            ) : null}

            <div className="space-y-1.5">
              <label className="text-sm font-medium" htmlFor="runtime-build">
                Build
              </label>
              <select
                id="runtime-build"
                value={build}
                onChange={(event) => setBuild(event.target.value)}
                className="h-9 w-full rounded-md border border-input bg-background px-3 py-1 text-sm"
              >
                {builds.map((option) => (
                  <option key={option.id} value={option.id}>
                    {option.label}
                    {option.driver ? ` (driver ${option.driver})` : ""}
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
                disabled={busy}
              >
                {install.isPending
                  ? "Downloading…"
                  : status.torch_available
                    ? "Switch to this build"
                    : "Install"}
              </Button>

              {status.torch_available ? (
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => remove.mutate()}
                  disabled={busy}
                >
                  Remove
                </Button>
              ) : null}
            </div>

            {install.isPending ? (
              <p className="text-sm text-muted-foreground">
                Downloading the libraries. This is a few hundred megabytes,
                and it can take a while.
              </p>
            ) : null}

            {install.isSuccess ? (
              <div className="rounded-md border border-emerald-900 bg-emerald-950/40 p-3 text-sm">
                <p className="text-emerald-300">{install.data.detail}</p>
                <p className="mt-1 text-muted-foreground">
                  Restart Socrata for the change to take effect.
                </p>
              </div>
            ) : null}

            {note && !install.isSuccess ? (
              <p className="text-sm text-muted-foreground">{note}</p>
            ) : null}
          </>
        ) : null}
      </CardContent>
    </Card>
  );
}
