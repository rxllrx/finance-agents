import { useEffect, useState } from "react";

import { listRecentFilingAgentRuns } from "@/api/filingAgent";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { formatRelativeTime } from "@/lib/format";
import type {
  FilingAgentOutcome,
  SavedFilingAgentRunSummary,
} from "@/types/filingAgent";

type FilingAgentHistoryProps = {
  // The run shown in the answer card; null while none is shown.
  selectedRunIdentifier: number | null;
  // Changes after each answer, so the list is loaded again.
  refreshVersion: number;
  onSelectRun: (run: SavedFilingAgentRunSummary) => void;
};

type OutcomeBadge = {
  label: string;
  variant: "secondary" | "outline";
  className?: string;
};

const outcomeBadges: Record<FilingAgentOutcome, OutcomeBadge> = {
  answered: { label: "Answered", variant: "secondary" },
  refused: { label: "Refused", variant: "outline" },
  not_found: { label: "Not found", variant: "outline" },
  limit_reached: {
    label: "Limit reached",
    variant: "outline",
    className: "text-amber-700",
  },
};

const FilingAgentHistory = ({
  selectedRunIdentifier,
  refreshVersion,
  onSelectRun,
}: FilingAgentHistoryProps) => {
  const [recentRuns, setRecentRuns] = useState<
    SavedFilingAgentRunSummary[] | "loading" | "error"
  >("loading");

  useEffect(() => {
    const controller = new AbortController();

    async function loadRecentRuns() {
      try {
        const runs = await listRecentFilingAgentRuns(controller.signal);
        if (controller.signal.aborted) return;
        setRecentRuns(runs);
      } catch {
        if (controller.signal.aborted) return;
        setRecentRuns("error");
      }
    }

    void loadRecentRuns();
    return () => controller.abort();
  }, [refreshVersion]);

  return (
    <Card size="sm">
      <CardHeader>
        <CardTitle>
          <h2 id="recent-results-heading">Recent results</h2>
        </CardTitle>
      </CardHeader>
      <CardContent>
        {recentRuns === "error" ? (
          <p role="alert" className="text-sm text-muted-foreground">
            Recent results could not be loaded.
          </p>
        ) : recentRuns === "loading" ? (
          <div role="status" className="space-y-3">
            <span className="sr-only">Loading recent results…</span>
            <Skeleton className="h-4 w-full motion-reduce:animate-none" />
            <Skeleton className="h-4 w-3/5 motion-reduce:animate-none" />
          </div>
        ) : recentRuns.length === 0 ? (
          <p className="text-sm text-muted-foreground">No results yet.</p>
        ) : (
          // The list scrolls inside the card, so the page does not grow with the history.
          <nav
            aria-labelledby="recent-results-heading"
            className="max-h-72 overflow-y-auto"
          >
            <ul className="space-y-1 p-1">
              {recentRuns.map((run) => {
                const outcomeBadge = outcomeBadges[run.outcome];
                return (
                  <li key={run.runIdentifier}>
                    <button
                      type="button"
                      aria-current={
                        selectedRunIdentifier === run.runIdentifier
                          ? "true"
                          : undefined
                      }
                      className="block w-full space-y-1 rounded-md border border-transparent px-2.5 py-2 text-left hover:bg-muted focus-visible:outline-2 focus-visible:outline-ring aria-[current=true]:border-border aria-[current=true]:bg-muted"
                      onClick={() => onSelectRun(run)}
                    >
                      <span className="block text-sm font-medium wrap-anywhere">
                        {run.question}
                      </span>
                      <span className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
                        <time dateTime={run.createdAt}>
                          {formatRelativeTime(run.createdAt)}
                        </time>
                        <Badge
                          variant={outcomeBadge.variant}
                          className={outcomeBadge.className}
                        >
                          {outcomeBadge.label}
                        </Badge>
                      </span>
                    </button>
                  </li>
                );
              })}
            </ul>
          </nav>
        )}
      </CardContent>
    </Card>
  );
};

export default FilingAgentHistory;
