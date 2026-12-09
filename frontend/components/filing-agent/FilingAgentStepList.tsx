import { useId, useState } from "react";

import { Button } from "@/components/ui/button";
import type { FilingAgentRunStep } from "@/types/filingAgent";

import { ChevronDown, Loader2 } from "lucide-react";

type FilingAgentStepListProps = {
  steps: FilingAgentRunStep[];
  // "collapsed": behind a toggle, for a finished run.
  // "running": open, growing step by step and ending with a waiting row.
  // "open": open without a waiting row, for a run that was stopped or failed.
  display?: "collapsed" | "running" | "open";
};

// The arguments differ by tool, so only the plain values are listed, as "ticker: EXMP · form: 10-Q".
const describeStepArguments = (stepArguments: Record<string, unknown>) =>
  Object.entries(stepArguments)
    .filter(
      ([, argumentValue]) =>
        typeof argumentValue === "string" ||
        typeof argumentValue === "number" ||
        typeof argumentValue === "boolean",
    )
    .map(([argumentName, argumentValue]) => `${argumentName}: ${argumentValue}`)
    .join(" · ");

// The tool calls of one run. While the run is in progress the list is open and grows
// step by step; for a finished run it is collapsed at the bottom of the answer card.
const FilingAgentStepList = ({
  steps,
  display = "collapsed",
}: FilingAgentStepListProps) => {
  const [isExpanded, setIsExpanded] = useState(false);
  const stepListId = useId();
  const isRunning = display === "running";
  const isCollapsible = display === "collapsed";

  return (
    <section className="space-y-2">
      {!isCollapsible ? (
        <p className="text-sm font-medium">Steps ({steps.length})</p>
      ) : (
        <Button
          type="button"
          variant="ghost"
          size="sm"
          aria-expanded={isExpanded}
          aria-controls={stepListId}
          className="text-muted-foreground"
          onClick={() => setIsExpanded(!isExpanded)}
        >
          <ChevronDown
            className={`size-4 ${isExpanded ? "" : "-rotate-90"}`}
            aria-hidden="true"
          />
          How the agent searched ({steps.length}{" "}
          {steps.length === 1 ? "step" : "steps"})
        </Button>
      )}
      {(!isCollapsible || isExpanded) && (
        // The live region lets screen readers announce each step as it is added.
        <ol
          id={stepListId}
          aria-live="polite"
          className="space-y-3 pl-3 text-sm"
        >
          {steps.map((step, index) => (
            // The key of an earlier step never changes, so only a new row is added and fades in.
            <li
              key={`${index}-${step.toolName}`}
              className={`space-y-1 ${
                isRunning
                  ? "animate-in fade-in duration-200 motion-reduce:animate-none"
                  : ""
              }`}
            >
              <p className="break-words">
                {index + 1}.{" "}
                <span className="font-mono text-xs">{step.toolName}</span>
              </p>
              <p className="break-words text-muted-foreground">
                {describeStepArguments(step.arguments)}
              </p>
              <p className="text-muted-foreground tabular-nums">
                {step.evidenceIds.length}{" "}
                {step.evidenceIds.length === 1
                  ? "evidence record"
                  : "evidence records"}{" "}
                · {step.durationSeconds.toFixed(1)} s
              </p>
            </li>
          ))}
          {isRunning && (
            <li className="flex items-center gap-2 text-muted-foreground">
              <Loader2
                className="size-4 animate-spin motion-reduce:animate-none"
                aria-hidden="true"
              />
              Waiting for the next step…
            </li>
          )}
        </ol>
      )}
    </section>
  );
};

export default FilingAgentStepList;
