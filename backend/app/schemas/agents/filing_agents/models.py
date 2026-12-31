from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.base import CamelCaseModel

# The description of each field goes into the schema sent to the model, where it
# is the only explanation the model gets of how to fill that argument.
TICKER_DESCRIPTION = "Company stock ticker, for example MSFT for Microsoft."
ACCESSION_NUMBER_DESCRIPTION = (
    "Accession number of the filing from list_filings, "
    "for example 0001193125-26-436133."
)


class ToolArguments(BaseModel):
    """Shared settings for tool arguments: a field the tool does not define is an error."""

    model_config = ConfigDict(extra="forbid")


class SearchCompaniesArguments(ToolArguments):
    query: str = Field(
        description="A ticker or part of a company name, for example AAPL or apple."
    )


class ListFilingsArguments(ToolArguments):
    ticker: str = Field(description=TICKER_DESCRIPTION)
    # No default value: the model must always write form, and writes null for all forms.
    form: Literal["10-K", "10-Q", "8-K", "20-F"] | None = Field(
        description=(
            "Only return filings of this form. "
            "Use null to return all four supported forms."
        )
    )


class GetFinancialFactsArguments(ToolArguments):
    ticker: str = Field(description=TICKER_DESCRIPTION)
    concept: str = Field(
        description=(
            "Exact US-GAAP concept name without the namespace prefix, for example "
            "RevenueFromContractWithCustomerExcludingAssessedTax for Microsoft's revenue."
        )
    )


class SearchFilingTextArguments(ToolArguments):
    ticker: str = Field(description=TICKER_DESCRIPTION)
    accession_number: str = Field(description=ACCESSION_NUMBER_DESCRIPTION)
    query: str = Field(
        description=(
            "Financial line names or topic keywords, for example purchases of "
            "property and equipment. Quotes and punctuation are ignored, not "
            "treated as exact-match operators."
        )
    )


class ListFilingSectionsArguments(ToolArguments):
    ticker: str = Field(description=TICKER_DESCRIPTION)
    accession_number: str = Field(description=ACCESSION_NUMBER_DESCRIPTION)


class ReadFilingSectionArguments(ToolArguments):
    ticker: str = Field(description=TICKER_DESCRIPTION)
    accession_number: str = Field(description=ACCESSION_NUMBER_DESCRIPTION)
    section_label: str = Field(
        description=(
            "Label of the section, copied exactly from list_filing_sections, "
            "for example Item 1A or Part I, Item 2."
        )
    )
    # No default value: the model must always write it, and writes null to
    # start at the beginning of the section.
    start_paragraph_number: int | None = Field(
        description=(
            "Paragraph number to start reading from. Use null for the start of "
            "the section. To continue, use the next_paragraph_number of the "
            "previous result."
        )
    )


class FilingEvidenceSource(CamelCaseModel):
    """The SEC filing a piece of evidence was taken from."""

    accession_number: str
    form: str
    filing_date: str
    filing_url: str


class FilingEvidenceCompany(CamelCaseModel):
    ticker: str
    central_index_key: str


class FilingNumericValue(CamelCaseModel):
    """The actual fact period, not the filing's headline reporting period."""

    company: FilingEvidenceCompany
    concept: str
    value: int | float
    unit: str
    # None denotes an instant balance; end_date is then its as-of date.
    start_date: str | None
    end_date: str


class FilingReportedNumericRecord(FilingNumericValue):
    source: FilingEvidenceSource


class FilingEvidenceBase(CamelCaseModel):
    """Identifiers are unique within one run; the collector must enforce this.

    Resolve identifiers only within that run. The collector deduplicates by
    the complete content, everything except evidence_id and tool_step_number.
    """

    evidence_id: str
    # One-based position in this run's tool steps, assigned by the collector.
    tool_step_number: int = Field(ge=1)


class FilingReportedNumericEvidence(FilingEvidenceBase):
    """Reported means directly disclosed, not independently verified."""

    kind: Literal["reported_numeric"] = "reported_numeric"
    record: FilingReportedNumericRecord


class FilingTextRecord(CamelCaseModel):
    """A complete selected passage and source, before run identifiers are assigned."""

    kind: Literal["text"] = "text"
    company: FilingEvidenceCompany
    source: FilingEvidenceSource
    paragraph_number: int = Field(ge=1)
    text: str
    # Preserve headings as headings, rather than presenting them as body text.
    is_heading: bool
    # The Item section the paragraph belongs to, for example "Item 1A". None
    # before the first Item heading and for forms other than 10-K and 10-Q.
    section_label: str | None


class FilingTextEvidence(FilingEvidenceBase, FilingTextRecord):
    """A selected passage linked to a specific tool step in one run."""


# The kind field selects the matching model when validating an evidence item.
FilingEvidence = Annotated[
    FilingReportedNumericEvidence | FilingTextEvidence,
    Field(discriminator="kind"),
]


class FilingModelClaim(BaseModel):
    """One assertion written by the model; the backend resolves its sources.

    No field has a default value: the model must write every field and uses
    null for the ones that do not apply.
    """

    model_config = ConfigDict(extra="forbid")

    text: str
    evidence_ids: list[str] = Field(min_length=1)
    # The company the claim is about; checked against the cited evidence.
    ticker: str | None
    value: int | float | None
    unit: str | None
    start_date: str | None
    end_date: str | None
    # True when the model combined amounts itself; such values are not checked.
    is_model_calculation: bool


class FilingModelAnswer(BaseModel):
    """The model's final reply. refused and limit_reached are set by the harness."""

    model_config = ConfigDict(extra="forbid")

    outcome: Literal["answered", "not_found"]
    answer: str
    # The section_label of the section the question asked to summarize, for
    # example "Item 1A"; null for every other kind of question. The backend
    # keeps it only when the cited passages are in that section.
    summarized_section: str | None
    claims: list[FilingModelClaim]

    # Runs after the fields are validated. A rule across two fields cannot be
    # written in the JSON schema sent to the model, so it is checked here.
    @model_validator(mode="after")
    def reject_claims_when_not_found(self):
        if self.outcome == "not_found" and self.claims:
            raise ValueError("A not_found answer must not contain claims.")
        return self


class FilingClaimSource(CamelCaseModel):
    """Where a cited piece of evidence comes from, copied from this run's evidence."""

    evidence_id: str
    company: FilingEvidenceCompany
    source: FilingEvidenceSource
    # Set for numeric evidence; None for text evidence.
    start_date: str | None
    end_date: str | None
    # Set for text evidence; None for numeric evidence.
    paragraph_number: int | None


class FilingClaimCheck(CamelCaseModel):
    """Deterministic check result; passed never proves the analytical reasoning.

    passed: every applicable check matched the cited current-run evidence.
    failed: at least one check did not match; failures explain each mismatch.
    not_checked: the value was calculated by the model, so no check applies.
    """

    status: Literal["passed", "failed", "not_checked"]
    methods: list[Literal["reported_numeric", "passage_amount", "quotation"]]
    matched_evidence_ids: list[str]
    # Fields the method could not check, for example a passage amount's period.
    unchecked_fields: list[Literal["unit", "period"]]
    failures: list[str]
    note: str | None


class FilingAnswerClaim(CamelCaseModel):
    """A model claim plus the sources and check result the backend attached."""

    text: str
    evidence_ids: list[str]
    ticker: str | None
    value: int | float | None
    unit: str | None
    start_date: str | None
    end_date: str | None
    is_model_calculation: bool
    sources: list[FilingClaimSource]
    check: FilingClaimCheck


class FilingClaimCheckStatistics(CamelCaseModel):
    """Counts over the final claims of one run, computed by the runner."""

    # Claims with status passed or failed; not_checked claims are left out.
    checked_claim_count: int = Field(ge=0)
    failed_claim_count: int = Field(ge=0)
    # Claims that failed in the answer that was sent back for correction.
    revised_claim_count: int = Field(ge=0)
    revision_count: int = Field(ge=0, le=1)


class FilingAgentQuestionRequest(CamelCaseModel):
    question: str = Field(min_length=3, max_length=500)
    thread_identifier: str | None = None


class FilingAgentRunStep(CamelCaseModel):
    """One tool call of a run: what was asked, not the full tool result."""

    tool_name: str
    # The arguments the model wrote; their fields differ by tool.
    arguments: dict[str, Any]
    # The evidence this step added to the run.
    evidence_ids: list[str]
    duration_seconds: float


class FilingAgentRunSnapshot(CamelCaseModel):
    """The result of one run, as saved in single_agent_runs.result_snapshot."""

    outcome: Literal["answered", "not_found", "refused", "limit_reached"]
    answer: str
    claims: list[FilingAnswerClaim]
    # Amounts in the answer prose that no claim supports, as written.
    uncited_amounts: list[str]
    evidence: list[FilingEvidence]
    steps: list[FilingAgentRunStep]
    limit_reached: Literal["steps", "time"] | None
    claim_check_statistics: FilingClaimCheckStatistics
    # Set when the answer is a summary of one section and every cited passage
    # is in it. The default keeps rows saved before this field readable.
    summarized_section: str | None = None


class FilingAgentRunResponse(FilingAgentRunSnapshot):
    """The snapshot plus the identifier of its saved row."""

    run_identifier: int
    thread_identifier: str | None = None


class SavedFilingAgentRun(CamelCaseModel):
    run_identifier: int
    question: str
    status: Literal["completed", "refused", "failed"]
    # None for a failed run, which has no answer to show.
    result: FilingAgentRunResponse | None


class SavedFilingAgentConversationTurn(CamelCaseModel):
    """One finished question of a conversation and its result."""

    question: str
    result: FilingAgentRunResponse


class SavedFilingAgentConversation(CamelCaseModel):
    """All finished turns of one thread, oldest first."""

    thread_identifier: str
    turns: list[SavedFilingAgentConversationTurn]
    # True when a follow-up can still join the thread: its latest run finished
    # and the checkpointer still has the thread.
    can_continue: bool


class SavedFilingAgentRunSummary(CamelCaseModel):
    """One row of the recent-runs list; failed runs are not listed."""

    run_identifier: int
    question: str
    created_at: datetime
    status: Literal["completed", "refused"]
    outcome: Literal["answered", "not_found", "refused", "limit_reached"]


class SavedFilingAgentConversationSummary(CamelCaseModel):
    """One row of the conversations list: the runs of the user that share a thread.

    A run saved without a thread identifier is a conversation of its own, with
    one question. Failed and stopped runs are not counted.
    """

    thread_identifier: str | None
    first_question: str
    question_count: int
    latest_question_at: datetime
    latest_run_identifier: int
    latest_outcome: Literal["answered", "not_found", "refused", "limit_reached"]
