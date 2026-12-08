import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "@/api/client";
import { Button } from "@/components/ui/button";

/**
 * A notice that the extraction libraries are missing.
 *
 * The desktop app ships without torch, so the first thing a user sees is
 * that the app cannot read PDFs yet.  This offers the fix right there.
 */
export function RuntimeNotice() {
  const queryClient = useQueryClient();

  const runtime = useQuery({
    queryKey: ["runtime"],
    queryFn: () => api.getRuntime(),
    // The libraries do not change on their own, but the install does.
    refetchInterval: 30_000,
  });

  const install = useMutation({
    mutationFn: (build: string) => api.installRuntime(build),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["runtime"] });
    },
  });

  const status = runtime.data?.status;
  // Only when there is nothing usable at all: a build that is installed but
  // not the selected one is a question for the settings, not a notice on
  // every screen.
  if (!status || !status.needs_install || status.torch_available) return null;

  const gpu = status.cuda_available;
  const suggested = gpu ? "cu124" : "cpu";

  return (
    <div className="rounded-lg border border-amber-300 bg-amber-50 p-4 dark:border-amber-800 dark:bg-amber-950/40">
      <p className="text-sm font-medium text-amber-900 dark:text-amber-200">
        The extraction libraries are not installed
      </p>
      <p className="mt-1 text-sm text-muted-foreground">
        {status.detail} Socrata cannot read PDFs until they are there. The
        download is a few hundred megabytes for the CPU build, and several
        gigabytes for the CUDA one.
      </p>

      <div className="mt-3 flex flex-wrap items-center gap-2">
        <Button
          size="sm"
          onClick={() => install.mutate(suggested)}
          disabled={install.isPending}
        >
          {install.isPending
            ? "Downloading…"
            : gpu
              ? "Install the CUDA build"
              : "Install the CPU build"}
        </Button>

        <Button
          size="sm"
          variant="outline"
          asChild
        >
          <Link to="/settings">Choose a build</Link>
        </Button>
      </div>

      {install.isSuccess ? (
        <p className="mt-3 text-sm text-emerald-700 dark:text-emerald-300">
          {install.data.detail} Restart Socrata for it to take effect.
        </p>
      ) : null}

      {install.isError ? (
        <p className="mt-3 text-sm text-red-600 dark:text-red-400">
          {(install.error as Error).message}
        </p>
      ) : null}
    </div>
  );
}
