import { Fragment } from "react";

import type { FilingAgentRunResponse } from "@/types/filingAgent";

import FilingAgentClaimList from "./FilingAgentClaimList";
import FilingAgentSectionSummary from "./FilingAgentSectionSummary";
import FilingAgentStepList from "./FilingAgentStepList";

import { ExternalLink, Info, TriangleAlert } from "lucide-react";

type FilingAgentResultProps = {
  // The question the result answers; shown so a reopened result names its question.
  question: string;
  filingAgentResult: FilingAgentRunResponse;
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

// A source line the backend adds below the answer: "- [MSFT 10-Q, filed ...](https://www.sec.gov/...)".
const sourceLinePattern = /^- \[(.+)\]\((https:\/\/www\.sec\.gov\/\S+)\)$/;

// Shows a source line as a link and every other line of the answer as plain text.
const renderAnswerLine = (answerLine: string) => {
  const sourceLineMatch = answerLine.match(sourceLinePattern);
  if (!sourceLineMatch) return answerLine;
  const [, sourceLabel, filingUrl] = sourceLineMatch;
  return (
    <a
      href={filingUrl}
      target="_blank"
      rel="noopener noreferrer"
      aria-label={`${sourceLabel}, opens on sec.gov in a new tab`}
      className="inline-flex items-center gap-1 rounded-md text-sm text-muted-foreground underline-offset-4 hover:text-foreground hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-foreground"
    >
      <span>{sourceLabel}</span>
      <ExternalLink className="size-3.5 shrink-0" aria-hidden="true" />
    </a>
  );
};

// One finished result: its question, answer, claims and steps. Shared by the
// answer card and by an earlier turn of the conversation that was opened.
const FilingAgentResult = ({
  question,
  filingAgentResult,
}: FilingAgentResultProps) => {
  const outcomeNotice = getOutcomeNotice(filingAgentResult);
  // A refusal and a not-found answer are explanations, not findings, so they are muted.
  const isAnswerMuted =
    filingAgentResult.outcome === "refused" ||
    filingAgentResult.outcome === "not_found";
  const failedClaimCount = filingAgentResult.claims.filter(
    (claim) => claim.check.status === "failed",
  ).length;

  return (
    <>
      <p className="text-sm break-words text-muted-foreground">{question}</p>
      {outcomeNotice && (
        <p className="flex items-start gap-2 text-sm font-medium text-muted-foreground">
          <Info className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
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
      {/* The answer is plain text except for its source links; whitespace-pre-line keeps the line breaks. */}
      <p
        className={`whitespace-pre-line break-words leading-relaxed ${
          isAnswerMuted ? "text-sm text-muted-foreground" : ""
        }`}
      >
        {filingAgentResult.answer.split("\n").map((answerLine, index) => (
          // The lines of a finished answer never change, so the position is a stable key.
          <Fragment key={index}>
            {index > 0 && "\n"}
            {renderAnswerLine(answerLine)}
          </Fragment>
        ))}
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
    </>
  );
};

export default FilingAgentResult;
