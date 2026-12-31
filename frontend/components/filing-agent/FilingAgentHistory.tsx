import { useEffect, useState } from "react";

import { listRecentFilingAgentConversations } from "@/api/filingAgent";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { formatRelativeTime } from "@/lib/format";
import type {
  FilingAgentOutcome,
  SavedFilingAgentConversationSummary,
} from "@/types/filingAgent";

type FilingAgentHistoryProps = {
  // The run shown in the answer card; null while none is shown.
  selectedRunIdentifier: number | null;
  // Changes after each answer, so the list is loaded again.
  refreshVersion: number;
  onSelectConversation: (
    conversation: SavedFilingAgentConversationSummary,
  ) => void;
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
  onSelectConversation,
}: FilingAgentHistoryProps) => {
  const [recentConversations, setRecentConversations] = useState<
    SavedFilingAgentConversationSummary[] | "loading" | "error"
  >("loading");

  useEffect(() => {
    const controller = new AbortController();

    async function loadRecentConversations() {
      try {
        const conversations = await listRecentFilingAgentConversations(
          controller.signal,
        );
        if (controller.signal.aborted) return;
        setRecentConversations(conversations);
      } catch {
        if (controller.signal.aborted) return;
        setRecentConversations("error");
      }
    }

    void loadRecentConversations();
    return () => controller.abort();
  }, [refreshVersion]);

  return (
    <Card size="sm">
      <CardHeader>
        <CardTitle>
          <h2 id="conversations-heading">Conversations</h2>
        </CardTitle>
      </CardHeader>
      <CardContent>
        {recentConversations === "error" ? (
          <p role="alert" className="text-sm text-muted-foreground">
            Conversations could not be loaded.
          </p>
        ) : recentConversations === "loading" ? (
          <div role="status" className="space-y-3">
            <span className="sr-only">Loading conversations…</span>
            <Skeleton className="h-4 w-full motion-reduce:animate-none" />
            <Skeleton className="h-4 w-3/5 motion-reduce:animate-none" />
          </div>
        ) : recentConversations.length === 0 ? (
          <p className="text-sm text-muted-foreground">
            No conversations yet. Ask a question to start one.
          </p>
        ) : (
          // The list scrolls inside the card, so the page does not grow with the history.
          <nav
            aria-labelledby="conversations-heading"
            className="max-h-72 overflow-y-auto"
          >
            <ul className="space-y-1 p-1">
              {recentConversations.map((conversation) => {
                const questionCountLabel =
                  conversation.questionCount === 1
                    ? "1 question"
                    : `${conversation.questionCount} questions`;
                // A conversation of several questions has no single outcome to show.
                const outcomeBadge =
                  conversation.questionCount === 1
                    ? outcomeBadges[conversation.latestOutcome]
                    : null;
                return (
                  <li key={conversation.latestRunIdentifier}>
                    <button
                      type="button"
                      aria-current={
                        selectedRunIdentifier ===
                        conversation.latestRunIdentifier
                          ? "true"
                          : undefined
                      }
                      className="block w-full space-y-1 rounded-md border border-transparent px-2.5 py-2 text-left hover:bg-muted focus-visible:outline-2 focus-visible:outline-ring aria-[current=true]:border-border aria-[current=true]:bg-muted"
                      onClick={() => onSelectConversation(conversation)}
                    >
                      <span className="block text-sm font-medium wrap-anywhere">
                        {conversation.firstQuestion}
                      </span>
                      <span className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
                        <span>{questionCountLabel}</span>
                        <time dateTime={conversation.latestQuestionAt}>
                          {formatRelativeTime(conversation.latestQuestionAt)}
                        </time>
                        {outcomeBadge && (
                          <Badge
                            variant={outcomeBadge.variant}
                            className={outcomeBadge.className}
                          >
                            {outcomeBadge.label}
                          </Badge>
                        )}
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
