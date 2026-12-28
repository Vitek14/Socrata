import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "@/api/client";
import { Button } from "@/components/ui/button";

/**
 * A notice that no model is set up.
 *
 * Warn before the first dialogue, but don't block local PDF plans or cards.
 */
export function LlmNotice() {
  const health = useQuery({
    queryKey: ["health"],
    queryFn: api.health,
    refetchInterval: 60_000,
  });

  // An older backend does not report this; say nothing rather than guess.
  if (!health.data || health.data.llm_configured !== false) return null;

  return (
    <div className="mb-4 rounded-lg border border-amber-300 bg-amber-50 p-4 dark:border-amber-800 dark:bg-amber-950/40">
      <p className="text-sm font-medium text-amber-900 dark:text-amber-200">
        The language model is not configured
      </p>
      <p className="mt-1 text-sm text-muted-foreground">
        {health.data.llm_detail ||
          "Choose a provider for topic lessons, AI drafts and tutor dialogues."} You can still read PDFs, group chapters locally and make cards manually.
      </p>
      <Button size="sm" variant="outline" className="mt-3" asChild>
        <Link to="/settings">Open the settings</Link>
      </Button>
    </div>
  );
}
