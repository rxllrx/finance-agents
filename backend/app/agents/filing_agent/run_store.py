from datetime import datetime, timezone

from sqlalchemy import Text, cast, func, insert, select

from app.agents.filing_agent.graph import build_graph
from app.database import engine
from app.schemas.agents.filing_agents.models import (
    FilingAgentRunResponse,
    FilingAgentRunSnapshot,
    SavedFilingAgentConversation,
    SavedFilingAgentConversationSummary,
    SavedFilingAgentConversationTurn,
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
    # The thread the run belongs to; the runner creates one when the request has none.
    thread_identifier: str,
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
        thread_identifier=thread_identifier,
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


def get_saved_filing_agent_conversation(
    thread_identifier: str,
) -> SavedFilingAgentConversation | None:
    """Read every run of one thread and return its finished turns, oldest first.

    Returns None when the thread has no finished run.
    """
    statement = (
        select(
            single_agent_runs.c.run_identifier,
            single_agent_runs.c.question,
            single_agent_runs.c.status,
            single_agent_runs.c.result_snapshot,
        )
        .where(single_agent_runs.c.thread_identifier == thread_identifier)
        .order_by(single_agent_runs.c.run_identifier)
    )
    with engine.connect() as connection:
        runs = connection.execute(statement).mappings().all()
    # A failed run has no answer to show, so it is not a turn.
    turns = [
        SavedFilingAgentConversationTurn(
            question=run["question"],
            # The identifier is not in the snapshot; it comes from the row.
            result=FilingAgentRunResponse.model_validate(
                {**run["result_snapshot"], "run_identifier": run["run_identifier"]}
            ),
        )
        for run in runs
        if run["status"] in ("completed", "refused")
    ]
    if not turns:
        return None
    # A failed latest run may have left part of its turn in the thread, so a
    # follow-up would continue from a broken history.
    latest_run_finished = runs[-1]["status"] in ("completed", "refused")
    # A thread saved before the checkpointer used PostgreSQL has results in
    # this table but no checkpoint, so the model would not know its history.
    thread_snapshot = build_graph().get_state(
        {"configurable": {"thread_id": thread_identifier}}
    )
    return SavedFilingAgentConversation(
        thread_identifier=thread_identifier,
        turns=turns,
        can_continue=latest_run_finished and bool(thread_snapshot.values),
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


def list_recent_filing_agent_conversations(
    owner_username: str,
) -> list[SavedFilingAgentConversationSummary]:
    """List the user's latest conversations, newest first, in two queries.

    single_agent_runs            one row per question
          |  query 1: filter, group by conversation, aggregate, sort, limit
          v
    conversations                one row per conversation: the counts, the
          |                      latest time and two run identifiers, no text
          |  collect the earliest and latest run identifier of each
          v
    wanted_run_identifiers       a list of integers
          |  query 2: the runs with those identifiers
          v
    runs                         one row per run: its question and outcome
          |  index by run identifier
          v
    run_by_identifier            run identifier -> run
          |  each conversation looks up its two runs
          v
    the returned summaries       first question from the earliest run,
                                 outcome from the latest run
    """
    # Runs with the same thread identifier form one conversation. A run saved
    # before thread identifiers existed has none, so its own run identifier is
    # the key and it becomes a conversation of one question.
    conversation_grouping_key = func.coalesce(
        single_agent_runs.c.thread_identifier,
        cast(single_agent_runs.c.run_identifier, Text),
    )
    latest_question_at = func.max(single_agent_runs.c.created_at)
    latest_run_identifier = func.max(single_agent_runs.c.run_identifier)
    conversations_statement = (
        select(
            # Every run of a group has the same thread identifier (or none), so
            # max only satisfies the rule that a grouped column is an aggregate.
            func.max(single_agent_runs.c.thread_identifier).label("thread_identifier"),
            func.count().label("question_count"),
            latest_question_at.label("latest_question_at"),
            func.min(single_agent_runs.c.run_identifier).label(
                "earliest_run_identifier"
            ),
            latest_run_identifier.label("latest_run_identifier"),
        )
        .where(
            single_agent_runs.c.owner_username == owner_username,
            single_agent_runs.c.status.in_(("completed", "refused")),
        )
        .group_by(conversation_grouping_key)
        .order_by(latest_question_at.desc(), latest_run_identifier.desc())
        .limit(RECENT_FILING_AGENT_RUN_LIMIT)
    )
    with engine.connect() as connection:
        conversations = connection.execute(conversations_statement).mappings().all()
        # No aggregate gives "the question of the earliest run", so a second
        # query reads the earliest and the latest run of every conversation.
        wanted_run_identifiers = [
            conversation[column_name]
            for conversation in conversations
            for column_name in ("earliest_run_identifier", "latest_run_identifier")
        ]
        runs_statement = select(
            single_agent_runs.c.run_identifier,
            single_agent_runs.c.question,
            single_agent_runs.c.result_snapshot["outcome"].astext.label("outcome"),
        ).where(single_agent_runs.c.run_identifier.in_(wanted_run_identifiers))
        runs = connection.execute(runs_statement).mappings().all()
    run_by_identifier = {run["run_identifier"]: run for run in runs}
    return [
        SavedFilingAgentConversationSummary(
            thread_identifier=conversation["thread_identifier"],
            first_question=run_by_identifier[conversation["earliest_run_identifier"]][
                "question"
            ],
            question_count=conversation["question_count"],
            latest_question_at=conversation["latest_question_at"],
            latest_run_identifier=conversation["latest_run_identifier"],
            latest_outcome=run_by_identifier[conversation["latest_run_identifier"]][
                "outcome"
            ],
        )
        for conversation in conversations
    ]
