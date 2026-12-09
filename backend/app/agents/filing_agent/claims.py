"""Attach sources and check results to the model's claims, from this run's evidence only."""

from pydantic import ValidationError

from app.agents.filing_agent.verification import check_claim
from app.clients.ai_client import ModelServiceError
from app.schemas.agents.filing_agents.models import (
    FilingAnswerClaim,
    FilingClaimCheck,
    FilingClaimSource,
    FilingModelAnswer,
)


def parse_final_answer(text: str) -> FilingModelAnswer:
    """Read the model's final reply, which must be JSON in the FilingModelAnswer shape.

    A reply that cannot be read has no claims to check or correct, so the run
    fails with ModelServiceError instead of asking the model to revise.
    """
    try:
        return FilingModelAnswer.model_validate_json(text)
    except ValidationError as error:
        raise ModelServiceError(
            "The model returned an invalid final answer."
        ) from error


def get_evidence_source_record(evidence: dict) -> dict:
    """Return the part of an evidence item that holds its company and source filing.

    Numeric evidence keeps them inside "record"; text evidence holds them itself.
    """
    if evidence["kind"] == "reported_numeric":
        return evidence["record"]
    return evidence


def resolve_answer_claims(
    final_answer: FilingModelAnswer, evidence: list[dict]
) -> tuple[str, list[dict]]:
    """Return the answer with its citation list, and every claim with sources and a check.

    An evidence ID that is not in this run adds no source, and check_claim
    fails the claim for it.
    """
    evidence_by_identifier = {item["evidence_id"]: item for item in evidence}
    claims = []
    # The filings cited by any claim, keyed by company and accession number so
    # that each filing is listed once however many claims cite it.
    cited_filings = {}
    for model_claim in final_answer.claims:
        # dict.fromkeys drops repeated IDs and keeps their order.
        evidence_identifiers = list(dict.fromkeys(model_claim.evidence_ids))
        claim_sources = []
        for evidence_identifier in evidence_identifiers:
            if evidence_identifier not in evidence_by_identifier:
                continue
            source_record = get_evidence_source_record(
                evidence_by_identifier[evidence_identifier]
            )
            claim_source = FilingClaimSource(
                evidence_id=evidence_identifier,
                company=source_record["company"],
                source=source_record["source"],
                # A passage has no period and a numeric record no paragraph
                # number, so get returns None for the one that is absent.
                start_date=source_record.get("start_date"),
                end_date=source_record.get("end_date"),
                paragraph_number=source_record.get("paragraph_number"),
            )
            claim_sources.append(claim_source)
            filing_identity = (
                claim_source.company.central_index_key,
                claim_source.source.accession_number,
            )
            cited_filings[filing_identity] = claim_source
        claims.append(
            FilingAnswerClaim(
                **{**model_claim.model_dump(), "evidence_ids": evidence_identifiers},
                sources=claim_sources,
                # check_claim returns a plain dict, so it is validated into the
                # model here.
                check=FilingClaimCheck.model_validate(
                    check_claim(model_claim, evidence_by_identifier)
                ),
            ).model_dump()
        )

    # The model writes the prose; the links and filing details come from the
    # evidence, so the model cannot invent a citation.
    answer = final_answer.answer
    if cited_filings:
        citations = []
        for claim_source in cited_filings.values():
            source = claim_source.source
            citations.append(
                f"- [{claim_source.company.ticker} {source.form}, "
                f"filed {source.filing_date}, {source.accession_number}]"
                f"({source.filing_url})"
            )
        answer += "\n\nSources:\n" + "\n".join(citations)
    return answer, claims


def resolve_summarized_section(
    final_answer: FilingModelAnswer, evidence: list[dict]
) -> str | None:
    """Return the section the model says it summarized, when the evidence agrees.

    The model names the section; the cited passages decide. The label is kept
    only when there are at least two claims and every piece of evidence they
    cite is a passage from that section. Otherwise the answer is shown as an
    ordinary answer.
    """
    section_label = final_answer.summarized_section
    if section_label is None or len(final_answer.claims) < 2:
        return None
    evidence_by_identifier = {item["evidence_id"]: item for item in evidence}
    for model_claim in final_answer.claims:
        for evidence_identifier in model_claim.evidence_ids:
            cited_evidence = evidence_by_identifier.get(evidence_identifier)
            if (
                cited_evidence is None
                or cited_evidence["kind"] != "text"
                or cited_evidence["section_label"] != section_label
            ):
                return None
    return section_label


def flag_failed_claims(answer: str, claims: list[dict]) -> str:
    """List the claims that still fail at the end of the answer, so they are not hidden."""
    failed_claims = [claim for claim in claims if claim["check"]["status"] == "failed"]
    if not failed_claims:
        return answer
    heading = (
        f"\n\nClaim check: {len(failed_claims)} claim(s) did not match the cited "
        "evidence and remain unverified:"
    )
    lines = [heading]
    lines += [f"- {claim['text']}" for claim in failed_claims]
    return answer + "\n".join(lines)
