// These types match the response models in
// backend/app/schemas/agents/filing_agents/models.py field for field.

export type FilingAgentQuestionRequest = {
  question: string;
  // Continues the conversation of an earlier result; left out to start a new one.
  threadIdentifier?: string;
};

export type FilingEvidenceSource = {
  accessionNumber: string;
  form: string;
  filingDate: string;
  filingUrl: string;
};

export type FilingEvidenceCompany = {
  ticker: string;
  centralIndexKey: string;
};

export type FilingReportedNumericEvidence = {
  evidenceId: string;
  // One-based position in the steps of the run.
  toolStepNumber: number;
  kind: "reported_numeric";
  record: {
    company: FilingEvidenceCompany;
    concept: string;
    value: number;
    unit: string;
    // null for a balance at one date; endDate is then that date.
    startDate: string | null;
    endDate: string;
    source: FilingEvidenceSource;
  };
};

export type FilingTextEvidence = {
  evidenceId: string;
  toolStepNumber: number;
  kind: "text";
  company: FilingEvidenceCompany;
  source: FilingEvidenceSource;
  paragraphNumber: number;
  text: string;
  isHeading: boolean;
  sectionLabel: string | null;
};

// The kind field tells the two shapes apart.
export type FilingEvidence = FilingReportedNumericEvidence | FilingTextEvidence;

export type FilingClaimSource = {
  evidenceId: string;
  company: FilingEvidenceCompany;
  source: FilingEvidenceSource;
  startDate: string | null;
  endDate: string | null;
  paragraphNumber: number | null;
};

export type FilingClaimCheck = {
  status: "passed" | "failed" | "not_checked";
  methods: ("reported_numeric" | "passage_amount" | "quotation")[];
  matchedEvidenceIds: string[];
  uncheckedFields: ("unit" | "period")[];
  failures: string[];
  note: string | null;
};

export type FilingAnswerClaim = {
  text: string;
  evidenceIds: string[];
  ticker: string | null;
  value: number | null;
  unit: string | null;
  startDate: string | null;
  endDate: string | null;
  isModelCalculation: boolean;
  sources: FilingClaimSource[];
  check: FilingClaimCheck;
};

export type FilingClaimCheckStatistics = {
  checkedClaimCount: number;
  failedClaimCount: number;
  revisedClaimCount: number;
  revisionCount: number;
};

export type FilingAgentRunStep = {
  toolName: string;
  // The arguments differ by tool.
  arguments: Record<string, unknown>;
  evidenceIds: string[];
  durationSeconds: number;
};

export type FilingAgentRunError = {
  message: string;
};

export type FilingAgentOutcome =
  "answered" | "not_found" | "refused" | "limit_reached";

export type FilingAgentRunResponse = {
  runIdentifier: number;
  outcome: FilingAgentOutcome;
  answer: string;
  claims: FilingAnswerClaim[];
  uncitedAmounts: string[];
  evidence: FilingEvidence[];
  steps: FilingAgentRunStep[];
  limitReached: "steps" | "time" | null;
  claimCheckStatistics: FilingClaimCheckStatistics;
  // The section a summary answer covers, such as "Item 1A"; null for every other answer.
  summarizedSection: string | null;
  // The conversation this run belongs to; null for results saved before threads existed.
  threadIdentifier: string | null;
};

export type FilingAgentStreamEvent =
  | { event: "step"; data: FilingAgentRunStep }
  | { event: "result"; data: FilingAgentRunResponse }
  | { event: "error"; data: FilingAgentRunError };

// Where the run shown in the answer card is: not started, in progress, or how it ended.
export type FilingAgentRunStatus =
  "idle" | "running" | "finished" | "stopped" | "failed";

// One finished question of a conversation, kept so it stays readable after a follow-up.
export type FilingAgentConversationTurn = {
  question: string;
  result: FilingAgentRunResponse;
};

// All finished turns of one saved conversation, oldest first.
export type SavedFilingAgentConversation = {
  threadIdentifier: string;
  turns: FilingAgentConversationTurn[];
  // True when a follow-up can still join the conversation.
  canContinue: boolean;
};

export type SavedFilingAgentRun = {
  runIdentifier: number;
  question: string;
  status: "completed" | "refused" | "failed";
  // null for a failed run, which has no answer to show.
  result: FilingAgentRunResponse | null;
};

// One row of the recent-runs list; failed runs are not listed.
export type SavedFilingAgentRunSummary = {
  runIdentifier: number;
  question: string;
  createdAt: string;
  status: "completed" | "refused";
  outcome: FilingAgentOutcome;
};

// One row of the conversations list: the runs of the user that share a thread.
// A run saved without a thread identifier is a conversation of its own.
export type SavedFilingAgentConversationSummary = {
  threadIdentifier: string | null;
  firstQuestion: string;
  questionCount: number;
  latestQuestionAt: string;
  latestRunIdentifier: number;
  latestOutcome: FilingAgentOutcome;
};
