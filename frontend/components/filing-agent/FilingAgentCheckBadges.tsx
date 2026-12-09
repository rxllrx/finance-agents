import { Badge } from "@/components/ui/badge";
import type { FilingClaimCheck } from "@/types/filingAgent";

type FilingAgentCheckBadgesProps = {
  check: FilingClaimCheck;
};

type CheckBadge = {
  label: string;
  variant: "secondary" | "outline";
  className?: string;
};

// Labels name only what the backend compared; none of them says the answer is correct.
const buildCheckBadges = (check: FilingClaimCheck): CheckBadge[] => {
  if (check.status === "failed") {
    return [
      {
        label: "Does not match",
        variant: "outline",
        className: "border-destructive text-destructive",
      },
    ];
  }
  if (check.status === "not_checked") {
    return [{ label: "Not checked", variant: "outline" }];
  }
  const checkBadges: CheckBadge[] = [];
  if (
    check.methods.includes("reported_numeric") ||
    check.methods.includes("passage_amount")
  ) {
    checkBadges.push({ label: "Matches cited figure", variant: "secondary" });
  }
  if (check.methods.includes("quotation")) {
    checkBadges.push({ label: "Quotation found", variant: "secondary" });
  }
  return checkBadges;
};

// The check result of one claim, shared by the claim list and the section summary.
const FilingAgentCheckBadges = ({ check }: FilingAgentCheckBadgesProps) => (
  <div className="flex shrink-0 flex-wrap gap-2">
    {buildCheckBadges(check).map((checkBadge) => (
      <Badge
        key={checkBadge.label}
        variant={checkBadge.variant}
        className={checkBadge.className}
      >
        {checkBadge.label}
      </Badge>
    ))}
  </div>
);

export default FilingAgentCheckBadges;
