import logging
import time
from collections.abc import Iterator, Mapping
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from app.agents.filing_agent.cost import estimate_run_cost
from app.agents.filing_agent.graph import GRAPH_RECURSION_LIMIT, build_graph
from app.agents.filing_agent.model import get_model_name
from app.agents.filing_agent.prompts import SYSTEM_PROMPT
from app.agents.filing_agent.run_store import save_filing_agent_run
from app.agents.filing_agent.state import FilingAgentState
from app.schemas.agents.filing_agents.models import FilingClaimCheckStatistics

logger = logging.getLogger(__name__)


class FilingAgentRunError(Exception):
    """A run failed part way. partial_result holds the counters and steps collected so far."""

    def __init__(self, partial_result: dict):
        super().__init__("The filing agent run failed before it produced an answer")
        self.partial_result = partial_result


def build_run_statistics(state: Mapping[str, Any]) -> dict:
    """Collect the counters, steps and evidence of a run, whether it finished or failed.

    The parameter is a general read-only mapping because graph.stream yields
    plain dictionaries, not FilingAgentState.
    """
    return {
        "evidence": state["evidence"],
        "model_call_count": state["model_call_count"],
        "input_token_count": state["input_token_count"],
        "cache_read_token_count": state["cache_read_token_count"],
        "cache_write_token_count": state["cache_write_token_count"],
        "output_token_count": state["output_token_count"],
        # None when the model has no entry in the price table.
        "estimated_cost_usd": estimate_run_cost(
            get_model_name(),
            state["input_token_count"],
            state["cache_read_token_count"],
            state["cache_write_token_count"],
            state["output_token_count"],
        ),
        "steps": state["steps"],
    }


def build_claim_check_statistics(state: Mapping[str, Any]) -> dict:
    """Count the final claims by check result. Computed here, not stored in the state."""
    statuses = [claim["check"]["status"] for claim in state["claims"]]
    return FilingClaimCheckStatistics(
        # A not_checked claim was not compared with anything, so it is left out.
        checked_claim_count=sum(status != "not_checked" for status in statuses),
        failed_claim_count=statuses.count("failed"),
        revised_claim_count=state["revised_claim_count"],
        revision_count=state["revision_count"],
    ).model_dump()


def get_duration_milliseconds(run_start_time: float) -> int:
    return round((time.monotonic() - run_start_time) * 1000)


def stream_filing_agent_events(
    question: str, owner_username: str | None = None
) -> Iterator[dict]:
    """Run the graph and yield one step event per tool call, then one result event."""
    # Measured here, not from the state's start_time, which a graph node sets
    # only after the run has begun.
    run_start_time = time.monotonic()
    initial_state: FilingAgentState = {
        "answer": "",
        "claims": [],
        "evidence": [],
        "messages": [SystemMessage(SYSTEM_PROMPT), HumanMessage(question)],
        "model_call_count": 0,
        "cache_read_token_count": 0,
        "cache_write_token_count": 0,
        "input_token_count": 0,
        "limit_reached": None,
        "outcome": None,
        "output_token_count": 0,
        "revised_claim_count": 0,
        "revision_count": 0,
        "revision_requested": False,
        "start_time": 0,
        "steps": [],
        "summarized_section": None,
        "uncited_amounts": [],
    }
    graph = build_graph()
    latest_state = initial_state
    try:
        # stream yields the whole state after every node, so latest_state always
        # holds what was finished before a failure.
        observed_steps_count = 0
        for state in graph.stream(
            initial_state,
            {"recursion_limit": GRAPH_RECURSION_LIMIT},
            stream_mode="values",
        ):
            latest_state = state
            steps = state["steps"][observed_steps_count:]
            for step in steps:
                yield {"event": "step", "data": step}
            observed_steps_count = len(state["steps"])
    except GeneratorExit:
        # The caller closed the generator, which the streaming route does when
        # the client disconnects. The graph stops here, at a node boundary. The
        # finished part is saved as failed, so the calls already paid for are
        # on record.
        save_filing_agent_run(
            question,
            owner_username,
            build_run_statistics(latest_state),
            get_duration_milliseconds(run_start_time),
        )
        # A warning, because the application sets up no logging and the
        # default level hides info messages.
        logger.warning(
            "Filing agent run stopped after %s steps: the client disconnected",
            len(latest_state["steps"]),
        )
        # Closing must finish with the same exception, and nothing may be
        # yielded after it.
        raise
    except Exception as error:
        # Hand the finished part to the caller; "from error" keeps the original
        # error and its traceback attached.
        partial_result = build_run_statistics(latest_state)
        # No outcome in the partial result, so the row is saved as failed.
        save_filing_agent_run(
            question,
            owner_username,
            partial_result,
            get_duration_milliseconds(run_start_time),
        )
        raise FilingAgentRunError(partial_result) from error

    run_result = {
        "answer": latest_state["answer"],
        "outcome": latest_state["outcome"],
        "limit_reached": latest_state["limit_reached"],
        "claims": latest_state["claims"],
        "uncited_amounts": latest_state["uncited_amounts"],
        "summarized_section": latest_state["summarized_section"],
        "claim_check_statistics": build_claim_check_statistics(latest_state),
        **build_run_statistics(latest_state),
    }
    run_result["run_identifier"] = save_filing_agent_run(
        question,
        owner_username,
        run_result,
        get_duration_milliseconds(run_start_time),
    )

    yield {"event": "result", "data": run_result}


def run_filing_agent(question: str, *, owner_username: str | None = None) -> dict:
    """Run the graph and save one row for the run, also when the graph raises."""
    run_result: dict = {}
    # The generator saves the run itself; the step events are not needed here.
    for event in stream_filing_agent_events(question, owner_username=owner_username):
        if event["event"] == "result":
            run_result = event["data"]
    return run_result
