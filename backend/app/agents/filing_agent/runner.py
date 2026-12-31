import logging
import time
import uuid
from collections.abc import Iterator, Mapping
from typing import Any

from langchain_core.messages import (
    AIMessage,
    AnyMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from langchain_core.runnables import RunnableConfig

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


def build_initial_state(
    question: str, system_prompt: str, is_follow_up: bool, thread_evidence: list[dict]
) -> FilingAgentState:
    """Return the state a run starts from: the opening messages and empty counters."""
    # A follow-up adds only the question: the system prompt is already in the
    # thread's checkpoint, and a second one in the middle of the conversation
    # is rejected by the model.
    messages: list[AnyMessage]
    if is_follow_up:
        messages = [HumanMessage(question)]
    else:
        messages = [SystemMessage(system_prompt), HumanMessage(question)]
    return {
        "answer": "",
        "claims": [],
        "evidence": thread_evidence,
        "messages": messages,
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


def build_shortened_thread_messages(
    thread_messages: list[AnyMessage],
) -> list[AnyMessage]:
    """Return the earlier turns' messages that a follow-up sends in a shorter form.

    Every model call sends the whole thread, and most of it is passages read in
    earlier turns. The earlier answers already say what those passages were
    used for, and the evidence stays in the state for the claim checks, so a
    follow-up does not need the text again. Each returned message keeps the
    identifier of the one it stands for, which makes the messages reducer
    replace that message instead of adding a new one.
    """
    # The tool's name is on the model's request, not on the result.
    tool_names = {
        tool_call["id"]: tool_call["name"]
        for message in thread_messages
        if isinstance(message, AIMessage)
        for tool_call in message.tool_calls
    }
    shortened_messages: list[AnyMessage] = []
    for message in thread_messages:
        if isinstance(message, ToolMessage):
            shortened_messages.append(
                ToolMessage(
                    content=(
                        f"The result of this {tool_names[message.tool_call_id]} "
                        "call was removed to keep the conversation short. Its "
                        "evidence IDs can still be cited. Call the tool again if "
                        "you need the text or the figures themselves."
                    ),
                    tool_call_id=message.tool_call_id,
                    id=message.id,
                )
            )
        elif isinstance(message, AIMessage) and isinstance(message.content, list):
            # Anthropic signs each thinking block together with everything sent
            # before it, and rejects the request once an earlier tool result
            # has changed. A finished turn's thinking is not needed again.
            shortened_messages.append(
                message.model_copy(
                    update={
                        "content": [
                            block
                            for block in message.content
                            if not (
                                isinstance(block, dict)
                                and block.get("type")
                                in {"thinking", "redacted_thinking"}
                            )
                        ]
                    }
                )
            )
    return shortened_messages


def stream_filing_agent_events(
    question: str,
    owner_username: str | None = None,
    thread_identifier: str | None = None,
) -> Iterator[dict]:
    """Run the graph and yield one step event per tool call, then one result event."""
    # Measured here, not from the state's start_time, which a graph node sets
    # only after the run has begun.
    run_start_time = time.monotonic()
    if thread_identifier is None:
        thread_identifier = str(uuid.uuid4())
    graph = build_graph()
    run_configuration: RunnableConfig = {
        "recursion_limit": GRAPH_RECURSION_LIMIT,
        "configurable": {"thread_id": thread_identifier},
    }
    # A follow-up is a thread that already has a checkpoint, not a request that
    # carries a thread identifier: after a backend restart an old identifier
    # has no checkpoint and must start with the system prompt again.
    thread_snapshot = graph.get_state(run_configuration)
    is_follow_up = bool(thread_snapshot.values)
    # The evidence belongs to the thread: earlier messages refer to it by
    # evidence_id, so a follow-up starts from the saved list. A new thread has
    # no values, and so no evidence yet.
    thread_evidence = thread_snapshot.values.get("evidence", [])
    initial_state = build_initial_state(
        question, SYSTEM_PROMPT, is_follow_up, thread_evidence
    )
    # Empty for a new thread, which has no messages yet.
    initial_state["messages"] = [
        *build_shortened_thread_messages(thread_snapshot.values.get("messages", [])),
        *initial_state["messages"],
    ]
    latest_state = initial_state
    try:
        # stream yields the whole state after every node, so latest_state always
        # holds what was finished before a failure.
        observed_steps_count = 0
        for state in graph.stream(
            initial_state,
            run_configuration,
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
            thread_identifier,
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
            thread_identifier,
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
        thread_identifier,
        run_result,
        get_duration_milliseconds(run_start_time),
    )

    run_result["thread_identifier"] = thread_identifier

    yield {"event": "result", "data": run_result}


def run_filing_agent(
    question: str,
    *,
    owner_username: str | None = None,
    thread_identifier: str | None = None,
) -> dict:
    """Run the graph and save one row for the run, also when the graph raises."""
    run_result: dict = {}
    # The generator saves the run itself; the step events are not needed here.
    for event in stream_filing_agent_events(
        question, owner_username=owner_username, thread_identifier=thread_identifier
    ):
        if event["event"] == "result":
            run_result = event["data"]
    return run_result
