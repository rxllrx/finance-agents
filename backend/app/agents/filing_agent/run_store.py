from datetime import datetime, timezone

from sqlalchemy import insert, select

from app.database import engine
from app.schemas.agents.filing_agents.models import (
    FilingAgentRunResponse,
    FilingAgentRunSnapshot,
    SavedFilingAgentRun,
    SavedFilingAgentRunSummary,
)
from app.tables import single_agent_runs

RECENT_FILING_AGENT_RUN_LIMIT = 20

# The status column has three values; the four outcomes are kept in the snapshot.
STATUS_BY_OUTCOME = {
    "answered": "completed",
    "not_found": "completed",
    "limit_reached": "completed",
    "refused": "refused",
}


def save_filing_agent_run(
    question: str,
    # None for a run started from a script, which no signed-in user owns.
    owner_username: str | None,
    run_result: dict,
    duration_milliseconds: int,
) -> int:
    """Save one run and return its identifier.

    run_result is what run_filing_agent returns, or the partial result of a
    failed run, which has the counters, steps and evidence but no outcome.
    """
    outcome = run_result.get("outcome")
    status = "failed" if outcome is None else STATUS_BY_OUTCOME[outcome]
    # A failed run has no claims, so it has no claim check counts either.
    claim_check_statistics = run_result.get("claim_check_statistics") or {}
    run_insert_statement = insert(single_agent_runs).values(
        question=question,
        owner_username=owner_username,
        result_snapshot=(
            None
            if status == "failed"
            else FilingAgentRunSnapshot.model_validate(run_result).model_dump(
                mode="json"
            )
        ),
        status=status,
        limit_reached=run_result.get("limit_reached"),
        model_call_count=run_result["model_call_count"],
        input_token_count=run_result["input_token_count"],
        output_token_count=run_result["output_token_count"],
        cache_read_token_count=run_result["cache_read_token_count"],
        cache_write_token_count=run_result["cache_write_token_count"],
        estimated_cost_usd=run_result["estimated_cost_usd"],
        duration_milliseconds=duration_milliseconds,
        steps=run_result["steps"],
        checked_claim_count=claim_check_statistics.get("checked_claim_count"),
        failed_claim_count=claim_check_statistics.get("failed_claim_count"),
        revised_claim_count=claim_check_statistics.get("revised_claim_count"),
        revision_count=claim_check_statistics.get("revision_count"),
        created_at=datetime.now(timezone.utc),
    )
    with engine.begin() as connection:
        return connection.execute(
            run_insert_statement.returning(single_agent_runs.c.run_identifier)
        ).scalar_one()


def get_saved_filing_agent_run(
    run_identifier: int, owner_username: str
) -> SavedFilingAgentRun | None:
    statement = select(
        single_agent_runs.c.question,
        single_agent_runs.c.status,
        single_agent_runs.c.result_snapshot,
    ).where(
        single_agent_runs.c.run_identifier == run_identifier,
        single_agent_runs.c.owner_username == owner_username,
    )
    with engine.connect() as connection:
        row = connection.execute(statement).mappings().one_or_none()
    if row is None:
        return None
    result_snapshot = row["result_snapshot"]
    return SavedFilingAgentRun(
        run_identifier=run_identifier,
        question=row["question"],
        status=row["status"],
        result=(
            None
            if result_snapshot is None
            # The identifier is not in the snapshot; it comes from the row.
            else FilingAgentRunResponse.model_validate(
                {**result_snapshot, "run_identifier": run_identifier}
            )
        ),
    )


def list_recent_filing_agent_runs(
    owner_username: str,
) -> list[SavedFilingAgentRunSummary]:
    statement = (
        select(
            single_agent_runs.c.run_identifier,
            single_agent_runs.c.question,
            single_agent_runs.c.created_at,
            single_agent_runs.c.status,
            # Only the outcome is read from the snapshot, not the whole answer.
            single_agent_runs.c.result_snapshot["outcome"].astext.label("outcome"),
        )
        .where(
            single_agent_runs.c.owner_username == owner_username,
            single_agent_runs.c.status.in_(("completed", "refused")),
        )
        .order_by(
            single_agent_runs.c.created_at.desc(),
            single_agent_runs.c.run_identifier.desc(),
        )
        .limit(RECENT_FILING_AGENT_RUN_LIMIT)
    )
    with engine.connect() as connection:
        rows = connection.execute(statement).mappings().all()
    return [
        SavedFilingAgentRunSummary(
            run_identifier=row["run_identifier"],
            question=row["question"],
            created_at=row["created_at"],
            status=row["status"],
            outcome=row["outcome"],
        )
        for row in rows
    ]
