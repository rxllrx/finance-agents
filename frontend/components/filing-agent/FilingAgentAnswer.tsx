import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import type {
  FilingAgentRunResponse,
  FilingAgentRunStatus,
  FilingAgentRunStep,
} from "@/types/filingAgent";

import FilingAgentResult from "./FilingAgentResult";
import FilingAgentStepList from "./FilingAgentStepList";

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
                <FilingAgentResult
                  question={question}
                  filingAgentResult={filingAgentResult}
                />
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
