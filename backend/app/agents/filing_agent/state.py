from typing import Literal

from langgraph.graph import MessagesState


class FilingAgentState(MessagesState):
    # The final answer shown to the user: the model's prose plus the citation
    # list, or one of the fixed messages.
    answer: str
    # Each claim with its sources and check result, as plain dictionaries.
    claims: list[dict]
    # The whole run's evidence. No operator.add: the tools node returns the
    # complete list, which replaces the previous one.
    evidence: list[dict]
    model_call_count: int
    # Input tokens read from and written to the prompt cache. Both are already
    # part of input_token_count; they are kept apart because they cost less
    # and more than an ordinary input token.
    cache_read_token_count: int
    cache_write_token_count: int
    input_token_count: int
    limit_reached: Literal["steps", "time"] | None
    # answered and not_found come from the model's final answer; refused and
    # limit_reached are set by the harness.
    outcome: Literal["answered", "not_found", "refused", "limit_reached"] | None
    output_token_count: int
    # How many claims failed in the answer that was sent back for correction.
    revised_claim_count: int
    # How many corrections were requested; at most one.
    revision_count: int
    # Set by the finalize node to send the run to the revise node, and cleared
    # by the revise node. The route after finalize reads only this field.
    revision_requested: bool
    start_time: float
    # The section a summary answer covers, kept only when the cited passages
    # are all in it; None for every other answer.
    summarized_section: str | None
    # The tool calls of this turn. No operator.add: the tools node returns the
    # complete list, and the empty list each turn starts with replaces the
    # previous turn's steps in the thread's checkpoint.
    steps: list[dict]
    # Amounts in the answer prose that no claim supports, as written.
    uncited_amounts: list[str]
