import {
  describeConcept,
  formatFilingPeriod,
  formatFilingValue,
} from "@/lib/format";
import type { FilingEvidence } from "@/types/filingAgent";

import FilingAgentSourceLink from "./FilingAgentSourceLink";

type FilingAgentEvidenceItemProps = {
  evidence: FilingEvidence;
};

// One evidence record a claim cites, shown inside the claim's Details.
const FilingAgentEvidenceItem = ({
  evidence,
}: FilingAgentEvidenceItemProps) => (
  <li className="space-y-1 rounded-md border p-3 text-sm">
    {evidence.kind === "reported_numeric" && (
      <>
        {/* The concept tells a reader which figure was read, which the check cannot judge. */}
        <p className="break-words">
          {describeConcept(evidence.record.concept)}
        </p>
        <p className="font-mono text-xs break-all text-muted-foreground">
          {evidence.record.concept}
        </p>
        <p className="tabular-nums">
          {formatFilingValue(evidence.record.value, evidence.record.unit)} ·{" "}
          {formatFilingPeriod(
            evidence.record.startDate,
            evidence.record.endDate,
          )}
        </p>
        <p className="text-muted-foreground">
          <FilingAgentSourceLink
            ticker={evidence.record.company.ticker}
            source={evidence.record.source}
          />
        </p>
      </>
    )}
    {evidence.kind === "text" && (
      <>
        <p className="text-muted-foreground">
          {evidence.sectionLabel ? `${evidence.sectionLabel} · ` : ""}
          paragraph {evidence.paragraphNumber}
        </p>
        {/* Headings stay headings, so they are not read as body text. */}
        <blockquote
          className={`border-l-2 pl-3 break-words whitespace-pre-wrap ${evidence.isHeading ? "font-medium" : ""}`}
        >
          {evidence.text}
        </blockquote>
        <p className="text-muted-foreground">
          <FilingAgentSourceLink
            ticker={evidence.company.ticker}
            source={evidence.source}
          />
        </p>
      </>
    )}
  </li>
);

export default FilingAgentEvidenceItem;
