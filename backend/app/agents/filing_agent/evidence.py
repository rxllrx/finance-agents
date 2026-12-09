"""Collect only retrieved evidence within one agent run."""

import json

from pydantic import TypeAdapter

from app.schemas.agents.filing_agents.models import FilingEvidence


def evidence_content_key(evidence: dict) -> str:
    """Match complete content, including company, source, period and text.

    Exclude run provenance so repeat retrievals reuse the first evidence ID.
    Different values or text remain distinct even at the same source location.
    """
    return json.dumps(
        {
            field_name: value
            for field_name, value in evidence.items()
            if field_name not in {"evidence_id", "tool_step_number"}
        },
        sort_keys=True,
        ensure_ascii=False,
    )


def collect_tool_evidence(
    evidence: list[dict], tool_name: str, tool_result: dict, tool_step_number: int
) -> list[dict]:
    """Add this tool call's new evidence to the run's list and return what it used.

    evidence is the whole run's list and is appended to in place. The returned
    list holds only this step's evidence, including items reused from earlier
    steps, which keep their first evidence_id and tool_step_number.
    """
    if "error" in tool_result:
        return []
    if tool_name == "get_financial_facts":
        # A reported record has no kind of its own, so wrap it in the evidence shape.
        contents = [
            {"kind": "reported_numeric", "record": reported_record}
            for reported_record in tool_result["reported_records"]
        ]
    elif tool_name in {"search_filing_text", "read_filing_section"}:
        contents = tool_result["text_records"]
    else:
        contents = []

    # The same items as evidence, looked up by content to find repeats.
    existing_evidence = {evidence_content_key(item): item for item in evidence}
    # This step's evidence, which is the return value.
    selected_evidence = []
    # The IDs already in selected_evidence, so each item is listed once.
    selected_identifiers = set()
    # FilingEvidence is a union of two models, so it needs an adapter to validate.
    evidence_adapter = TypeAdapter(FilingEvidence)

    for content in contents:
        # The length is read on every pass, because a pass may have just appended.
        candidate = evidence_adapter.validate_python(
            {
                **content,
                "evidence_id": f"evidence-{len(evidence) + 1}",
                "tool_step_number": tool_step_number,
            }
        ).model_dump()
        content_key = evidence_content_key(candidate)
        selected = existing_evidence.get(content_key)
        if selected is None:
            # First retrieval of this content: keep the candidate.
            selected = candidate
            evidence.append(selected)
            # Keep the lookup in step with the list for the rest of this loop.
            existing_evidence[content_key] = selected
        # New or reused, list it for this step unless it is already listed.
        if selected["evidence_id"] not in selected_identifiers:
            selected_evidence.append(selected)
            selected_identifiers.add(selected["evidence_id"])
    return selected_evidence
