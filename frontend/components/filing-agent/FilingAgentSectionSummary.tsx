import { splitClaimQuotation } from "@/lib/format";
import type { FilingAnswerClaim } from "@/types/filingAgent";

import FilingAgentCheckBadges from "./FilingAgentCheckBadges";
import FilingAgentSourceLink from "./FilingAgentSourceLink";

import { Info } from "lucide-react";

type FilingAgentSectionSummaryProps = {
  claims: FilingAnswerClaim[];
  // The section every claim quotes from, such as "Item 1A".
  sectionLabel: string;
};

// A section summary: each point in the model's words above the sentence that supports it.
const FilingAgentSectionSummary = ({
  claims,
  sectionLabel,
}: FilingAgentSectionSummaryProps) => {
  // Every claim of a summary cites the same filing, so the first source names it.
  const filingSource = claims[0]?.sources[0];

  return (
    <section className="space-y-4">
      <h2 className="flex flex-wrap items-center gap-x-1 text-sm font-medium">
        <span>Summary of {sectionLabel}</span>
        {filingSource && (
          <>
            <span aria-hidden="true">·</span>
            <FilingAgentSourceLink
              ticker={filingSource.company.ticker}
              source={filingSource.source}
            />
          </>
        )}
      </h2>
      <ol className="list-decimal space-y-4 pl-5">
        {claims.map((claim, index) => {
          const { point, quotation } = splitClaimQuotation(claim.text);
          const paragraphNumber = claim.sources[0]?.paragraphNumber ?? null;
          return (
            <li key={`${index}-${claim.text}`} className="space-y-2">
              <p className="break-words">{point}</p>
              {quotation && (
                <blockquote className="border-l-2 pl-3 text-sm break-words text-muted-foreground">
                  “{quotation}”
                </blockquote>
              )}
              {/* A wrapping row, so on a phone the badge moves under the paragraph number. */}
              <div className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
                {paragraphNumber !== null && (
                  <span>paragraph {paragraphNumber}</span>
                )}
                <FilingAgentCheckBadges check={claim.check} />
              </div>
              {claim.check.failures.length > 0 && (
                <ul className="space-y-1 text-sm break-words text-destructive">
                  {claim.check.failures.map((failure) => (
                    <li key={failure}>{failure}</li>
                  ))}
                </ul>
              )}
            </li>
          );
        })}
      </ol>
      <p className="flex items-start gap-2 text-sm text-muted-foreground">
        <Info className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
        Each quotation was found in the section. Whether a point is a fair
        reading of its quotation is not checked.
      </p>
    </section>
  );
};

export default FilingAgentSectionSummary;
