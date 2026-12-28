import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/api/client";
import { ErrorNote } from "@/components/Layout";
import { Button } from "@/components/ui/button";

// Keep the chosen PDF in memory while installing from the upload panel.
export function MineruSetup({ installed = false }: { installed?: boolean }) {
  const cache = useQueryClient();
  const install = useMutation({
    mutationFn: api.installMineru,
    onSettled: async () => {
      await Promise.all([
        cache.invalidateQueries({ queryKey: ["mineru-progress"] }),
        cache.invalidateQueries({ queryKey: ["capabilities"] }),
      ]);
    },
  });
  // Reconnect if the user left the page while the backend kept installing.
  const { data: setup } = useQuery({
    queryKey: ["mineru-progress"],
    queryFn: api.getMineruProgress,
    refetchInterval: query => install.isPending || query.state.data?.active ? 1000 : false,
  });
  const busy = install.isPending || setup?.active;

  return (
    <div className="space-y-2 text-xs">
      <p className="text-muted-foreground">
        Uses private Python in your library folder. Models download on first use.
        Start with Flash for a smaller download. Standard and Advanced can require several GB.
      </p>
      <Button size="sm" variant={installed ? "outline" : "default"} onClick={() => install.mutate()} disabled={busy}>
        {busy ? "Installing and checking…" : installed ? "Check / repair installation" : "Install MinerU"}
      </Button>
      {busy && (
        <div className="space-y-1">
          <progress aria-label="MinerU installation" className="h-1.5 w-full accent-primary" />
          <p role="status">{setup?.phase || "Preparing installation"}…</p>
          <p className="text-muted-foreground">{setup?.elapsed ?? 0}s elapsed · Keep Socrata open. This can take several minutes.</p>
        </div>
      )}
      {!busy && installed && install.isSuccess && (
        <p role="status" className="text-emerald-700 dark:text-emerald-400">
          Ready. Choose MinerU as the extractor and save settings, or select it when uploading.
        </p>
      )}
      {install.isError && <ErrorNote>{install.error.message}</ErrorNote>}
    </div>
  );
}
