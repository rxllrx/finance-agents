import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import type {
  FilingAgentRunResponse,
  FilingAgentRunStatus,
  FilingAgentRunStep,
} from "@/types/filingAgent";

import FilingAgentClaimList from "./FilingAgentClaimList";
import FilingAgentSectionSummary from "./FilingAgentSectionSummary";
import FilingAgentStepList from "./FilingAgentStepList";

import { Info, TriangleAlert } from "lucide-react";

type FilingAgentAnswerProps = {
  // The question the result answers; shown so a reopened result names its question.
  question: string;
  runStatus: FilingAgentRunStatus;
  // The steps received so far; kept when the run is stopped or fails.
  runSteps: FilingAgentRunStep[];
  filingAgentResult: FilingAgentRunResponse | null;
  filingAgentError: string | null;
  onStop: () => void;
  onRetry: () => void;
};

// Only reachable when a case is missing. Passing an outcome that was not
// handled to a never parameter makes TypeScript report the missing case.
const assertUnreachable = (value: never): never => {
  throw new Error(`Unhandled outcome: ${String(value)}`);
};

// The line above the answer text that names how the run ended; null for a normal answer.
const getOutcomeNotice = (
  filingAgentResult: FilingAgentRunResponse,
): string | null => {
  switch (filingAgentResult.outcome) {
    case "answered":
      return null;
    case "refused":
      return "Not answered: outside what this assistant does.";
    case "not_found":
      return "Not found in the filings searched.";
    case "limit_reached":
      return filingAgentResult.limitReached === "time"
        ? "The time limit was reached; this answer uses what was found so far."
        : "The step limit was reached; this answer uses what was found so far.";
    default:
      return assertUnreachable(filingAgentResult.outcome);
  }
};

const FilingAgentAnswer = ({
  question,
  runStatus,
  runSteps,
  filingAgentResult,
  filingAgentError,
  onStop,
  onRetry,
}: FilingAgentAnswerProps) => {
  const isRunning = runStatus === "running";
  const outcomeNotice = filingAgentResult
    ? getOutcomeNotice(filingAgentResult)
    : null;
  // A refusal and a not-found answer are explanations, not findings, so they are muted.
  const isAnswerMuted =
    filingAgentResult?.outcome === "refused" ||
    filingAgentResult?.outcome === "not_found";
  const failedClaimCount = filingAgentResult
    ? filingAgentResult.claims.filter(
        (claim) => claim.check.status === "failed",
      ).length
    : 0;

  return (
    // The live region stays mounted so screen readers announce each new answer or error.
    <div aria-live="polite">
      {runStatus !== "idle" && (
        <Card>
          <CardHeader>
            <CardTitle>Answer</CardTitle>
          </CardHeader>
          <CardContent className="space-y-6">
            {/* Running, stopped and failed share one block, so the step list stays
                in place and its rows are not added again when the run ends. */}
            {runStatus !== "finished" && (
              <div className="space-y-4">
                {isRunning && (
                  <p className="text-sm break-words text-muted-foreground">
                    Working on: {question}
                  </p>
                )}
                {runStatus === "stopped" && (
                  <p className="text-sm text-muted-foreground">
                    Stopped. No answer was produced.
                  </p>
                )}
                {runStatus === "failed" && (
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <p role="alert" className="text-destructive">
                      {filingAgentError}
                    </p>
                    <Button type="button" variant="outline" onClick={onRetry}>
                      Retry
                    </Button>
                  </div>
                )}
                {(isRunning || runSteps.length > 0) && (
                  <FilingAgentStepList
                    steps={runSteps}
                    display={isRunning ? "running" : "open"}
                  />
                )}
                {isRunning && (
                  <div className="flex justify-end">
                    <Button type="button" variant="outline" onClick={onStop}>
                      Stop
                    </Button>
                  </div>
                )}
              </div>
            )}
            {runStatus === "finished" && filingAgentResult && (
              <div className="space-y-4 animate-in fade-in slide-in-from-bottom-2 duration-300 motion-reduce:animate-none">
                <p className="text-sm break-words text-muted-foreground">
                  {question}
                </p>
                {outcomeNotice && (
                  <p className="flex items-start gap-2 text-sm font-medium text-muted-foreground">
                    <Info
                      className="mt-0.5 size-4 shrink-0"
                      aria-hidden="true"
                    />
                    {outcomeNotice}
                  </p>
                )}
                {/* Shown above the answer so a failed check is seen before the text is read. */}
                {failedClaimCount > 0 && (
                  <p className="flex items-start gap-2 text-sm font-medium text-amber-700">
                    <TriangleAlert
                      className="mt-0.5 size-4 shrink-0"
                      aria-hidden="true"
                    />
                    {failedClaimCount === 1
                      ? "1 claim does not match the filing record it cites."
                      : `${failedClaimCount} claims do not match the filing records they cite.`}
                  </p>
                )}
                {/* The answer is plain text; whitespace-pre-line keeps its line breaks. */}
                <p
                  className={`whitespace-pre-line break-words leading-relaxed ${
                    isAnswerMuted ? "text-sm text-muted-foreground" : ""
                  }`}
                >
                  {filingAgentResult.answer}
                </p>
                {/* In a summary the claims are the points, so they are shown as a list, not behind a toggle. */}
                {filingAgentResult.summarizedSection ? (
                  <FilingAgentSectionSummary
                    claims={filingAgentResult.claims}
                    sectionLabel={filingAgentResult.summarizedSection}
                  />
                ) : (
                  filingAgentResult.claims.length > 0 && (
                    <FilingAgentClaimList
                      claims={filingAgentResult.claims}
                      evidence={filingAgentResult.evidence}
                    />
                  )
                )}
                {filingAgentResult.uncitedAmounts.length > 0 && (
                  <p className="flex items-start gap-2 text-sm break-words text-amber-700">
                    <TriangleAlert
                      className="mt-0.5 size-4 shrink-0"
                      aria-hidden="true"
                    />
                    Numbers in the answer without a supporting claim:{" "}
                    {filingAgentResult.uncitedAmounts.join(", ")}
                  </p>
                )}
                {filingAgentResult.steps.length > 0 && (
                  <FilingAgentStepList steps={filingAgentResult.steps} />
                )}
                <p className="border-t pt-4 text-sm text-muted-foreground">
                  A check compares a claim with the filing record it cites. It
                  does not judge whether the answer is complete. Not investment
                  advice.
                </p>
              </div>
            )}
          </CardContent>
        </Card>
      )}
    </div>
  );
};

export default FilingAgentAnswer;
