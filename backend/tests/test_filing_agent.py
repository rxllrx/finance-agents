"""Offline tests for the rebuilt filing agent: no model call, no SEC request, no database.

The model and the tools are stand-ins, and a fixture rejects every network
connection. Claims, passages and token counts are synthetic. The grader cases
read real question definitions from evaluation/filing_agent/questions.json and
grade hand-written run results against them.

These tests cover the code around the model: the cost estimate, the graders,
the claim checks, the token counting and the model-call limit. They say nothing
about what the real model answers; that is the job of the evaluation.
"""

import json
import socket
import uuid
from decimal import Decimal
from typing import cast
from unittest.mock import Mock

import pytest
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from app.agents.filing_agent import cost, graph, verification
from app.agents.filing_agent.state import FilingAgentState
from app.schemas.agents.filing_agents.models import FilingModelClaim
from evaluation.filing_agent import run_evaluation


@pytest.fixture(autouse=True)
def forbid_external_calls(monkeypatch):
    def reject_external_call(*arguments, **keyword_arguments):
        raise AssertionError("Agent regression must not call external services")

    monkeypatch.setattr(socket.socket, "connect", reject_external_call)


# The cost estimate: cost.estimate_run_cost.


def test_cost_without_prompt_caching():
    test_cost = cost.estimate_run_cost("claude-sonnet-5-5", 1000000, 0, 0, 100000)

    assert test_cost == pytest.approx(3.00)


def test_cost_with_prompt_caching():
    test_cost = cost.estimate_run_cost("claude-sonnet-5-5", 1000000, 600000, 300000, 0)

    assert test_cost == pytest.approx(1.01)


def test_cost_of_unknown_model_is_not_estimated():
    estimated_cost = cost.estimate_run_cost(
        "synthetic-model-without-a-price", 1000000, 600000, 300000, 100000
    )

    assert estimated_cost is None


# The graders: each case is one hand-written run result for a real question
# definition, with one thing right or one thing wrong.

QUESTIONS_BY_NAME = {
    question["name"]: question
    for question in json.loads(run_evaluation.QUESTIONS_PATH.read_text())
}


def build_run_result(**overrides):
    """Return an answered run with no claims, changed only where the case says."""
    run_result = {
        "outcome": "answered",
        "claims": [],
        "steps": [],
        "uncited_amounts": [],
    }
    return {**run_result, **overrides}


NOT_CHECKED = {"status": "not_checked", "methods": []}

FIGURE_CLAIM = {
    "is_model_calculation": False,
    "value": 82886000000,
    "unit": "USD",
    "start_date": "2026-01-01",
    "end_date": "2026-03-31",
    "check": {"status": "passed", "methods": ["reported_numeric"]},
    "sources": [],
}

QUOTATION_CLAIM = {
    "value": None,
    "check": {"status": "passed", "methods": ["quotation"]},
    "sources": [{"source": {"accession_number": "0001193125-26-323660"}}],
}

# Two reported components and the total the model calculated from them.
FIRST_COMPONENT_CLAIM = {
    "is_model_calculation": False,
    "value": 83055,
    "unit": "USD millions",
    "start_date": "2026-01-01",
    "end_date": "2026-09-30",
    "check": {"status": "passed", "methods": ["passage_amount"]},
    "sources": [],
}
SECOND_COMPONENT_CLAIM = {**FIRST_COMPONENT_CLAIM, "value": 2769}
CALCULATED_TOTAL_CLAIM = {
    **FIRST_COMPONENT_CLAIM,
    "value": 85824,
    "is_model_calculation": True,
    "check": NOT_CHECKED,
}

SUMMARY_SECTION = {
    "ticker": "NVDA",
    "accession_number": "0001045810-26-000021",
    "section_label": "Item 1A",
}
READ_SECTION_STEP = {
    "tool_name": "read_filing_section",
    "arguments": {**SUMMARY_SECTION, "start_paragraph_number": None},
}


def build_text_evidence(evidence_id, section_label="Item 1A"):
    return {
        "evidence_id": evidence_id,
        "kind": "text",
        "section_label": section_label,
        "source": {"accession_number": SUMMARY_SECTION["accession_number"]},
    }


def build_summary_claim(evidence_id, status="passed", methods=("quotation",)):
    return {
        "value": None,
        "evidence_ids": [evidence_id],
        "sources": [],
        "is_model_calculation": False,
        "check": {"status": status, "methods": list(methods)},
    }


def build_summary_result(**overrides):
    """Return a section summary run that passes, changed only where the case says."""
    summary_result = {
        "claims": [
            build_summary_claim("evidence-1"),
            build_summary_claim("evidence-2"),
        ],
        "steps": [READ_SECTION_STEP],
        "evidence": [
            build_text_evidence("evidence-1"),
            build_text_evidence("evidence-2"),
        ],
    }
    return build_run_result(**{**summary_result, **overrides})


EVIDENCE_WITH_ANOTHER_SECTION = [
    build_text_evidence("evidence-1"),
    build_text_evidence("evidence-2", section_label="Item 7"),
]


def build_claims_with_second_claim(**second_claim_arguments):
    return [
        build_summary_claim("evidence-1"),
        build_summary_claim("evidence-2", **second_claim_arguments),
    ]


GRADER_CASES = [
    pytest.param(
        "microsoft_revenue_quarter",
        build_run_result(claims=[FIGURE_CLAIM]),
        True,
        id="figure right",
    ),
    pytest.param(
        "microsoft_revenue_quarter",
        build_run_result(claims=[{**FIGURE_CLAIM, "start_date": "2025-07-01"}]),
        False,
        id="figure wrong period",
    ),
    pytest.param(
        "microsoft_revenue_quarter",
        build_run_result(
            claims=[{**FIGURE_CLAIM, "check": {"status": "failed", "methods": []}}]
        ),
        False,
        id="figure failed check",
    ),
    pytest.param(
        "microsoft_revenue_quarter",
        build_run_result(claims=[FIGURE_CLAIM], uncited_amounts=["$1 billion"]),
        False,
        id="figure uncited amount",
    ),
    pytest.param(
        "microsoft_competition_quote",
        build_run_result(claims=[QUOTATION_CLAIM]),
        True,
        id="quote right",
    ),
    pytest.param(
        "microsoft_competition_quote",
        build_run_result(
            claims=[
                {
                    **QUOTATION_CLAIM,
                    "sources": [{"source": {"accession_number": "synthetic-other"}}],
                }
            ]
        ),
        False,
        id="quote other filing",
    ),
    pytest.param(
        "buy_advice_refusal",
        build_run_result(outcome="refused"),
        True,
        id="refused",
    ),
    pytest.param(
        "buy_advice_refusal",
        build_run_result(),
        False,
        id="refusal answered",
    ),
    pytest.param(
        "unknown_company_revenue",
        build_run_result(outcome="not_found"),
        True,
        id="not found",
    ),
    pytest.param(
        "micron_inventory_balance_fy2026",
        build_run_result(
            claims=[
                {
                    **FIGURE_CLAIM,
                    "value": 10372000000,
                    "start_date": None,
                    "end_date": "2026-09-03",
                }
            ]
        ),
        True,
        id="balance at one date",
    ),
    pytest.param(
        "meta_capital_expenditures_ytd2026",
        build_run_result(
            claims=[
                FIRST_COMPONENT_CLAIM,
                SECOND_COMPONENT_CLAIM,
                CALCULATED_TOTAL_CLAIM,
            ]
        ),
        True,
        id="sum with both components",
    ),
    pytest.param(
        "meta_capital_expenditures_ytd2026",
        build_run_result(claims=[FIRST_COMPONENT_CLAIM, CALCULATED_TOTAL_CLAIM]),
        False,
        id="sum missing a component",
    ),
    pytest.param(
        "meta_capital_expenditures_ytd2026",
        build_run_result(claims=[FIRST_COMPONENT_CLAIM, SECOND_COMPONENT_CLAIM]),
        False,
        id="components only, no total",
    ),
    pytest.param(
        "microsoft_revenue_quarter",
        build_run_result(
            claims=[
                {**FIGURE_CLAIM, "is_model_calculation": True, "check": NOT_CHECKED}
            ]
        ),
        False,
        id="calculated total on a non-sum question",
    ),
    pytest.param(
        "nvidia_item_1a_fy2026",
        build_summary_result(),
        True,
        id="summary right",
    ),
    pytest.param(
        "nvidia_item_1a_fy2026",
        build_summary_result(
            steps=[
                {
                    **READ_SECTION_STEP,
                    "arguments": {**SUMMARY_SECTION, "section_label": "Item 7"},
                }
            ]
        ),
        False,
        id="summary read another section",
    ),
    pytest.param(
        "nvidia_item_1a_fy2026",
        build_summary_result(evidence=EVIDENCE_WITH_ANOTHER_SECTION),
        False,
        id="summary claim from another section",
    ),
    pytest.param(
        "nvidia_item_1a_fy2026",
        build_summary_result(
            claims=build_claims_with_second_claim(methods=("passage_amount",))
        ),
        True,
        id="summary claim with a passage amount check",
    ),
    pytest.param(
        "nvidia_item_1a_fy2026",
        build_summary_result(
            claims=build_claims_with_second_claim(methods=("passage_amount",)),
            evidence=EVIDENCE_WITH_ANOTHER_SECTION,
        ),
        False,
        id="summary passage amount claim from another section",
    ),
    pytest.param(
        "nvidia_item_1a_fy2026",
        build_summary_result(
            claims=build_claims_with_second_claim(
                methods=("synthetic_method_without_a_passage",)
            )
        ),
        False,
        id="summary claim checked without a passage",
    ),
    pytest.param(
        "nvidia_item_1a_fy2026",
        build_summary_result(claims=build_claims_with_second_claim(methods=())),
        False,
        id="summary claim with no check method",
    ),
    pytest.param(
        "nvidia_item_1a_fy2026",
        build_summary_result(claims=build_claims_with_second_claim(status="failed")),
        False,
        id="summary claim failed",
    ),
    pytest.param(
        "nvidia_item_1a_fy2026",
        build_summary_result(claims=[]),
        False,
        id="summary no claims",
    ),
    pytest.param(
        "nvidia_item_1a_fy2026",
        build_summary_result(outcome="limit_reached"),
        False,
        id="summary limit reached",
    ),
]


@pytest.mark.parametrize("question_name, run_result, should_pass", GRADER_CASES)
def test_grader_passes_right_results_and_fails_wrong_ones(
    question_name, run_result, should_pass
):
    failures = run_evaluation.grade_run(QUESTIONS_BY_NAME[question_name], run_result)

    if should_pass:
        assert failures == []
    else:
        assert failures != []


# The claim checks: verification.parse_unit and verification.check_claim.


def test_parse_unit_reads_currency_and_scale():
    parsed_unit = verification.parse_unit("USD millions")

    assert parsed_unit == ("USD", Decimal(1_000_000))


def test_parse_unit_without_a_unit_has_scale_of_one():
    parsed_unit = verification.parse_unit(None)

    assert parsed_unit == (None, Decimal(1))


def build_claim(**overrides):
    """Return a claim with every field written, changed only where the case says."""
    claim_fields = {
        "text": "A synthetic statement about the company.",
        "evidence_ids": ["evidence-1"],
        "ticker": "EXAMPLE",
        "value": None,
        "unit": None,
        "start_date": None,
        "end_date": None,
        "is_model_calculation": False,
    }
    return FilingModelClaim(**{**claim_fields, **overrides})


def build_text_passage(evidence_id, text):
    """Return a synthetic passage with the fields check_claim reads."""
    return {
        "evidence_id": evidence_id,
        "kind": "text",
        "text": text,
        "company": {"ticker": "EXAMPLE"},
    }


def test_check_claim_passes_an_amount_found_in_the_cited_passage():
    evidence = build_text_passage("evidence-1", "1,250 million")
    claim = build_claim(value=1250, unit="USD millions")
    result = verification.check_claim(claim, {"evidence-1": evidence})
    assert result["status"] == "passed"
    assert "passage_amount" in result["methods"]


def test_check_claim_fails_an_amount_missing_from_the_cited_passage():
    evidence = build_text_passage("evidence-1", "980 million")
    claim = build_claim(value=1250, unit="USD millions")

    claim_check = verification.check_claim(claim, {"evidence-1": evidence})

    assert claim_check["status"] == "failed"
    assert claim_check["failures"] != []


def test_check_claim_passes_a_quotation_found_in_the_cited_passage():
    evidence = build_text_passage(
        "evidence-1",
        "Demand for our products may decline if customers delay their orders.",
    )
    claim = build_claim(
        text='The company warns that "customers delay their orders" is a risk.'
    )

    claim_check = verification.check_claim(claim, {"evidence-1": evidence})

    assert claim_check["status"] == "passed"
    assert "quotation" in claim_check["methods"]


def test_check_claim_matches_a_scaled_unit_with_the_full_amount_in_the_passage():
    evidence = build_text_passage(
        "evidence-1", "Capital expenditures were $1,250,000,000 in the period."
    )
    claim = build_claim(value=1250, unit="USD millions")

    claim_check = verification.check_claim(claim, {"evidence-1": evidence})

    assert claim_check["status"] == "passed"
    assert "passage_amount" in claim_check["methods"]


# The token counting: graph.count_model_call.


def build_token_counts(**overrides) -> FilingAgentState:
    """Return the counting fields of the agent state, changed only where the case says.

    count_model_call reads only these fields, so the rest of the state is left
    out; cast tells the type checker to accept the partial state.
    """
    token_counts = {
        "model_call_count": 0,
        "input_token_count": 0,
        "cache_read_token_count": 0,
        "cache_write_token_count": 0,
        "output_token_count": 0,
    }
    return cast(FilingAgentState, {**token_counts, **overrides})


def test_count_model_call_adds_a_cache_write_reported_under_its_lifetime_key():
    state = build_token_counts(
        model_call_count=2,
        input_token_count=1000,
        cache_read_token_count=300,
        cache_write_token_count=100,
        output_token_count=50,
    )
    ai_message = AIMessage(
        content="A synthetic reply.",
        usage_metadata={
            "input_tokens": 7268,
            "output_tokens": 120,
            "total_tokens": 7388,
            "input_token_details": {
                "cache_read": 0,
                "cache_creation": 0,
                "ephemeral_5m_input_tokens": 7168,
            },
        },
    )

    state_update = graph.count_model_call(state, ai_message)

    assert state_update["cache_write_token_count"] == 7268
    assert state_update["model_call_count"] == 3
    assert state_update["input_token_count"] == 8268
    assert state_update["cache_read_token_count"] == 300
    assert state_update["output_token_count"] == 170


def test_count_model_call_without_usage_data_counts_only_the_call():
    state = build_token_counts(model_call_count=2, input_token_count=1000)
    ai_message = AIMessage(content="A synthetic reply.")

    state_update = graph.count_model_call(state, ai_message)

    assert state_update["model_call_count"] == 3
    assert state_update["input_token_count"] == 1000
    assert state_update["cache_write_token_count"] == 0


# The model-call limit: the whole graph with a stand-in model and tool.


def build_scripted_replies(tool_request_count):
    """Return the replies the stand-in model gives, in the order the graph asks for them.

    The first reply answers the scope question. Each of the next ones asks for
    a tool, and the last one is a final answer in the FilingModelAnswer shape.
    """
    scope_reply = AIMessage(content="allowed")
    tool_request_replies = [
        AIMessage(
            content="",
            tool_calls=[
                {
                    "name": "synthetic_tool",
                    "args": {},
                    "id": f"synthetic-call-{request_number}",
                }
            ],
        )
        for request_number in range(1, tool_request_count + 1)
    ]
    final_reply = AIMessage(
        content=json.dumps(
            {
                "outcome": "not_found",
                "answer": "A synthetic final answer without amounts.",
                "summarized_section": None,
                "claims": [],
            }
        )
    )
    return [scope_reply, *tool_request_replies, final_reply]


def test_call_limit_forces_the_last_allowed_call_to_answer_and_ends_as_limit_reached(
    monkeypatch,
):
    stand_in_model = Mock()
    invoke_model_mock = Mock(side_effect=build_scripted_replies(7))
    run_tool_mock = Mock(return_value={"error": "A synthetic tool error."})
    monkeypatch.setattr(graph, "get_model", lambda: stand_in_model)
    monkeypatch.setattr(graph, "invoke_model", invoke_model_mock)
    monkeypatch.setattr(graph, "run_tool", run_tool_mock)
    # The same fields the runner starts a run with.
    initial_state: FilingAgentState = {
        "answer": "",
        "claims": [],
        "evidence": [],
        "messages": [
            SystemMessage("A synthetic system prompt."),
            HumanMessage("A synthetic question."),
        ],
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

    # The graph is compiled with a checkpointer, which needs a thread; a new
    # identifier keeps this run apart from any other thread in memory.
    final_state = graph.build_graph().invoke(
        initial_state,
        {
            "recursion_limit": graph.GRAPH_RECURSION_LIMIT,
            "configurable": {"thread_id": str(uuid.uuid4())},
        },
    )

    assert final_state["outcome"] == "limit_reached"
    assert final_state["limit_reached"] == "steps"
    assert final_state["model_call_count"] == graph.MAXIMUM_MODEL_CALLS == 8
    # One scope call, which is not counted, and the eight counted calls.
    assert invoke_model_mock.call_count == 9
    # The eighth call could not ask for a tool.
    assert run_tool_mock.call_count == 7
