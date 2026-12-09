import { useId, useState } from "react";

import { Button } from "@/components/ui/button";
import { formatFilingPeriod, formatFilingValue } from "@/lib/format";
import type { FilingAnswerClaim, FilingEvidence } from "@/types/filingAgent";

import FilingAgentCheckBadges from "./FilingAgentCheckBadges";
import FilingAgentEvidenceItem from "./FilingAgentEvidenceItem";
import FilingAgentSourceLink from "./FilingAgentSourceLink";

import { ChevronDown } from "lucide-react";

type FilingAgentClaimListProps = {
  claims: FilingAnswerClaim[];
  evidence: FilingEvidence[];
};

type FilingAgentClaimItemProps = {
  claim: FilingAnswerClaim;
  evidenceById: Map<string, FilingEvidence>;
};

// A numeric claim reads as "$12.3 billion · Jan 1 – Mar 31, 2026"; any other claim keeps its text.
const describeClaim = (claim: FilingAnswerClaim) => {
  if (claim.value === null) return claim.text;
  const formattedValue = formatFilingValue(claim.value, claim.unit);
  return claim.endDate
    ? `${formattedValue} · ${formatFilingPeriod(claim.startDate, claim.endDate)}`
    : formattedValue;
};

const FilingAgentClaimItem = ({
  claim,
  evidenceById,
}: FilingAgentClaimItemProps) => {
  const [isExpanded, setIsExpanded] = useState(false);
  const detailsId = useId();
  const citedEvidence = claim.evidenceIds.flatMap((evidenceId) => {
    const evidence = evidenceById.get(evidenceId);
    return evidence ? [evidence] : [];
  });
  const hasDetails =
    citedEvidence.length > 0 || claim.check.uncheckedFields.length > 0;

  return (
    <div className="space-y-2">
      {/* Below sm the badge sits on its own line under the claim. */}
      <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
        <p
          className={`break-words ${claim.value === null ? "" : "font-medium tabular-nums"}`}
        >
          {describeClaim(claim)}
        </p>
        <FilingAgentCheckBadges check={claim.check} />
      </div>
      {claim.check.failures.length > 0 && (
        <ul className="space-y-1 text-sm break-words text-destructive">
          {claim.check.failures.map((failure) => (
            <li key={failure}>{failure}</li>
          ))}
        </ul>
      )}
      {claim.check.status === "not_checked" && claim.check.note && (
        <p className="text-sm text-muted-foreground">{claim.check.note}</p>
      )}
      {claim.sources.map((claimSource) => {
        const sourceEvidence = evidenceById.get(claimSource.evidenceId);
        const sectionLabel =
          sourceEvidence?.kind === "text" ? sourceEvidence.sectionLabel : null;
        return (
          <p
            key={claimSource.evidenceId}
            className="text-sm break-words text-muted-foreground"
          >
            <FilingAgentSourceLink
              ticker={claimSource.company.ticker}
              source={claimSource.source}
            />
            {sectionLabel && ` · ${sectionLabel}`}
            {claimSource.paragraphNumber !== null &&
              ` · paragraph ${claimSource.paragraphNumber}`}
          </p>
        );
      })}
      {hasDetails && (
        <Button
          type="button"
          variant="ghost"
          size="sm"
          aria-expanded={isExpanded}
          aria-controls={detailsId}
          onClick={() => setIsExpanded(!isExpanded)}
        >
          <ChevronDown
            className={`size-4 ${isExpanded ? "" : "-rotate-90"}`}
            aria-hidden="true"
          />
          Details
        </Button>
      )}
      {isExpanded && (
        <div id={detailsId} className="space-y-2">
          {claim.check.uncheckedFields.length > 0 && (
            <p className="text-sm text-muted-foreground">
              {claim.check.uncheckedFields.join(" and ")} not checked
            </p>
          )}
          <ul className="space-y-2">
            {citedEvidence.map((evidence) => (
              <FilingAgentEvidenceItem
                key={evidence.evidenceId}
                evidence={evidence}
              />
            ))}
          </ul>
        </div>
      )}
    </div>
  );
};

const FilingAgentClaimList = ({
  claims,
  evidence,
}: FilingAgentClaimListProps) => {
  // Collapsed by default so the card reads as an answer; a failed check opens the
  // list, because a mismatch must be visible without expanding anything.
  const [isExpanded, setIsExpanded] = useState(
    claims.some((claim) => claim.check.status === "failed"),
  );
  const claimListId = useId();
  const evidenceById = new Map(
    evidence.map((evidenceItem) => [evidenceItem.evidenceId, evidenceItem]),
  );

  return (
    <section className="space-y-2">
      <Button
        type="button"
        variant="ghost"
        size="sm"
        aria-expanded={isExpanded}
        aria-controls={claimListId}
        onClick={() => setIsExpanded(!isExpanded)}
      >
        <ChevronDown
          className={`size-4 ${isExpanded ? "" : "-rotate-90"}`}
          aria-hidden="true"
        />
        Claims ({claims.length})
      </Button>
      {isExpanded && (
        <ol id={claimListId} className="divide-y">
          {claims.map((claim, index) => (
            <li key={`${index}-${claim.text}`} className="py-4">
              <FilingAgentClaimItem claim={claim} evidenceById={evidenceById} />
            </li>
          ))}
        </ol>
      )}
    </section>
  );
};

export default FilingAgentClaimList;
