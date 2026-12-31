import json
from collections.abc import Iterator
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse

from app.agents.filing_agent.run_store import (
    get_saved_filing_agent_conversation,
    get_saved_filing_agent_run,
    list_recent_filing_agent_conversations,
    list_recent_filing_agent_runs,
)
from app.agents.filing_agent.runner import (
    FilingAgentRunError,
    run_filing_agent,
    stream_filing_agent_events,
)
from app.constants.api import (
    FILING_AGENT_CONVERSATION_PATH,
    FILING_AGENT_CONVERSATIONS_PATH,
    FILING_AGENT_PATH,
    FILING_AGENT_RUN_PATH,
    FILING_AGENT_RUNS_PATH,
    FILING_AGENT_STREAM_PATH,
)
from app.exception_handlers import get_displayable_error_message
from app.schemas.agents.filing_agents.models import (
    FilingAgentQuestionRequest,
    FilingAgentRunResponse,
    FilingAgentRunStep,
    SavedFilingAgentConversation,
    SavedFilingAgentConversationSummary,
    SavedFilingAgentRun,
    SavedFilingAgentRunSummary,
)
from app.schemas.auth.models import User
from app.services.auth import auth_service

filing_agent_router = APIRouter()


def format_server_sent_events(events: Iterator[dict]) -> Iterator[str]:
    """Write each runner event as one Server-Sent Events message.

    A message is an event line, a data line holding one line of JSON, and a
    blank line that ends it.
    """
    try:
        for event in events:
            if event["event"] == "step":
                payload = FilingAgentRunStep.model_validate(event["data"])
            else:
                payload = FilingAgentRunResponse.model_validate(event["data"])
            # by_alias gives the camelCase names the JSON endpoint already returns.
            data = payload.model_dump_json(by_alias=True)
            yield f"event: {event['event']}\ndata: {data}\n\n"
    except FilingAgentRunError as error:
        error_message = get_displayable_error_message(error.__cause__)
        dumped_json = json.dumps({"message": error_message})
        yield f"event: error\ndata: {dumped_json}\n\n"


@filing_agent_router.post(FILING_AGENT_STREAM_PATH)
def stream_filing_agent(
    request: FilingAgentQuestionRequest,
    current_user: Annotated[User, Depends(auth_service.get_current_active_user)],
):
    """Answers one question and streams each tool call as it finishes.

    A plain generator is read in the thread pool, so the blocking model calls
    do not stall other requests.
    """
    events = stream_filing_agent_events(
        request.question,
        owner_username=current_user.username,
        thread_identifier=request.thread_identifier,
    )
    return StreamingResponse(
        format_server_sent_events(events),
        media_type="text/event-stream",
        # no-transform stops the Next.js proxy from gzip-compressing the stream,
        # which would hold every event back until the run ends.
        headers={"Cache-Control": "no-cache, no-transform"},
    )


@filing_agent_router.post(FILING_AGENT_PATH, response_model=FilingAgentRunResponse)
def ask_filing_agent(
    request: FilingAgentQuestionRequest,
    current_user: Annotated[User, Depends(auth_service.get_current_active_user)],
):
    """Answers one question with the filing agent and saves the run.

    A plain def runs in the thread pool, so the blocking model calls do not
    stall other requests.
    """
    try:
        return run_filing_agent(
            request.question,
            owner_username=current_user.username,
            thread_identifier=request.thread_identifier,
        )
    except FilingAgentRunError as error:
        # The runner has already saved the failed row. Raise the original
        # error so the global exception handlers map it to 502/503/504.
        if error.__cause__ is not None:
            raise error.__cause__
        raise


@filing_agent_router.get(
    FILING_AGENT_RUNS_PATH,
    response_model=list[SavedFilingAgentRunSummary],
)
def read_recent_filing_agent_runs(
    current_user: Annotated[User, Depends(auth_service.get_current_active_user)],
):
    return list_recent_filing_agent_runs(current_user.username)


@filing_agent_router.get(
    FILING_AGENT_CONVERSATIONS_PATH,
    response_model=list[SavedFilingAgentConversationSummary],
)
def read_recent_filing_agent_conversations(
    current_user: Annotated[User, Depends(auth_service.get_current_active_user)],
):
    return list_recent_filing_agent_conversations(current_user.username)


@filing_agent_router.get(FILING_AGENT_RUN_PATH, response_model=SavedFilingAgentRun)
def read_filing_agent_run(
    run_identifier: int,
    current_user: Annotated[User, Depends(auth_service.get_current_active_user)],
):
    saved_run = get_saved_filing_agent_run(run_identifier, current_user.username)
    if saved_run is None:
        raise HTTPException(status_code=404, detail="Filing agent run not found")
    return saved_run


@filing_agent_router.get(
    FILING_AGENT_CONVERSATION_PATH,
    response_model=SavedFilingAgentConversation,
    dependencies=[Depends(auth_service.get_current_active_user)],
)
def read_filing_agent_conversation(thread_identifier: str):
    saved_conversation = get_saved_filing_agent_conversation(thread_identifier)
    if saved_conversation is None:
        raise HTTPException(
            status_code=404, detail="Filing agent conversation not found"
        )
    return saved_conversation
