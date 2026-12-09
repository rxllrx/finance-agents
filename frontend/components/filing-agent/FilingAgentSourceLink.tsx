import type { FilingEvidenceSource } from "@/types/filingAgent";

import { ExternalLink } from "lucide-react";

type FilingAgentSourceLinkProps = {
  ticker: string;
  source: FilingEvidenceSource;
};

// The filing a claim or an evidence record comes from, as a link to sec.gov.
const FilingAgentSourceLink = ({
  ticker,
  source,
}: FilingAgentSourceLinkProps) => (
  <a
    href={source.filingUrl}
    target="_blank"
    rel="noopener noreferrer"
    aria-label={`${ticker} ${source.form} filed ${source.filingDate}, opens on sec.gov in a new tab`}
    className="inline-flex items-center gap-1 rounded-md underline-offset-4 hover:text-foreground hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-foreground"
  >
    <span>
      {ticker} · {source.form} · filed {source.filingDate}
    </span>
    <ExternalLink className="size-3.5 shrink-0" aria-hidden="true" />
  </a>
);

export default FilingAgentSourceLink;
