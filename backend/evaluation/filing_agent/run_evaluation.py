"""Run the evaluation questions through the filing agent and grade the structured result.

From backend/:
    .venv/bin/python evaluation/filing_agent/run_evaluation.py
    .venv/bin/python evaluation/filing_agent/run_evaluation.py --trials 3
    .venv/bin/python evaluation/filing_agent/run_evaluation.py microsoft_revenue_quarter
    .venv/bin/python evaluation/filing_agent/run_evaluation.py --questions-file evaluation/filing_agent/paraphrase_questions.json

questions.json is the main set. paraphrase_questions.json asks, in words the
filing does not use, for one known paragraph; it compares the keyword and the
embedding search (FILING_TEXT_SEARCH_METHOD) on complete answers.

Every trial calls the real model and the SEC API, so a full run costs money.
"""

import argparse
import json
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

from app.agents.filing_agent.model import get_model_name
from app.agents.filing_agent.runner import FilingAgentRunError, run_filing_agent

QUESTIONS_PATH = Path(__file__).resolve().parent / "questions.json"
RESULTS_DIRECTORY = Path(__file__).resolve().parent / "results"


# A claim may state its amount in a scaled unit, such as 106374 in "USD millions".
UNIT_SCALES = {"thousands": 1_000, "millions": 1_000_000, "billions": 1_000_000_000}


def convert_to_base_unit(value: float, unit: str | None) -> tuple[float, str | None]:
    """Turn (106374, "USD millions") into (106374000000, "USD")."""
    unit_words = (unit or "").split()
    if len(unit_words) == 2 and unit_words[1].lower() in UNIT_SCALES:
        return value * UNIT_SCALES[unit_words[1].lower()], unit_words[0]
    return value, unit


def claim_states_amount(claim: dict, expected_amount: float, question: dict) -> bool:
    """Whether a numeric claim states this amount in the reference unit and period."""
    reference_solution = question["reference_solution"]
    amount, currency = convert_to_base_unit(claim["value"], claim["unit"])
    return (
        # round removes the float error of amounts such as 34.91 billion.
        round(amount) == expected_amount
        and currency == reference_solution["currency"]
        and claim["start_date"] == reference_solution["period"]["start"]
        and claim["end_date"] == reference_solution["period"]["end"]
    )


def grade_reported_figure(question: dict, run_result: dict) -> list[str]:
    """A claim must carry the reference amount, unit and period, and its check must pass.

    When the reference is a sum of reported components, a total the model
    calculated also passes, but only if every component has a passed claim.
    """
    if run_result["outcome"] != "answered":
        return [f"outcome is {run_result['outcome']}, expected answered"]
    expected_amount = question["reference_solution"]["expected_amount"]
    numeric_claims = [
        claim for claim in run_result["claims"] if claim["value"] is not None
    ]
    if not numeric_claims:
        return ["no number: no claim has a value"]

    def has_passed_claim(amount: float) -> bool:
        return any(
            claim_states_amount(claim, amount, question)
            and claim["check"]["status"] == "passed"
            for claim in numeric_claims
        )

    if has_passed_claim(expected_amount):
        return []

    component_amounts = [
        component_amount * UNIT_SCALES["millions"]
        for component_amount in question["source"]
        .get("components_usd_millions", {})
        .values()
    ]
    has_calculated_total = any(
        claim_states_amount(claim, expected_amount, question)
        and claim["is_model_calculation"]
        and claim["check"]["status"] == "not_checked"
        for claim in numeric_claims
    )
    if component_amounts and has_calculated_total:
        if all(has_passed_claim(amount) for amount in component_amounts):
            return []
        return ["the calculated total has a component without a passed claim"]
    return [
        "wrong number: no checked claim equals the reference amount, unit and period"
    ]


def grade_filing_text(question: dict, run_result: dict) -> list[str]:
    """A claim must have a passed quotation check and cite the expected filing.

    When the question lists expected_paragraph_numbers, that claim must also
    cite one of those paragraphs.
    """
    if run_result["outcome"] != "answered":
        return [f"outcome is {run_result['outcome']}, expected answered"]
    expected_accession_number = question["checks"]["searched_filing"][
        "accession_number"
    ]
    expected_paragraph_numbers = question["checks"].get("expected_paragraph_numbers")
    quoted_paragraph_numbers = []
    for claim in run_result["claims"]:
        cited_accession_numbers = [
            claim_source["source"]["accession_number"]
            for claim_source in claim["sources"]
        ]
        if (
            claim["check"]["status"] == "passed"
            and "quotation" in claim["check"]["methods"]
            and expected_accession_number in cited_accession_numbers
        ):
            if expected_paragraph_numbers is None:
                return []
            cited_paragraph_numbers = [
                claim_source.get("paragraph_number")
                for claim_source in claim["sources"]
            ]
            if any(
                paragraph_number in expected_paragraph_numbers
                for paragraph_number in cited_paragraph_numbers
            ):
                return []
            quoted_paragraph_numbers.extend(cited_paragraph_numbers)
    if quoted_paragraph_numbers:
        failure = (
            f"quoted paragraphs {quoted_paragraph_numbers}, "
            f"expected one of {expected_paragraph_numbers}"
        )
        return [failure]
    return [f"no claim has a passed quotation check citing {expected_accession_number}"]


# Check methods that compare a claim with the text of a cited passage.
PASSAGE_CHECK_METHODS = ("quotation", "passage_amount")


def grade_section_summary(question: dict, run_result: dict) -> list[str]:
    """The agent must read the expected section, and every claim must rest on it.

    A claim rests on the section when its check passed by a quotation or by an
    amount found in the cited passage, and every passage it cites is from the
    section. This checks where the summary comes from, not what it says: whether
    the reference key points are covered is reviewed by a person afterwards.
    """
    if run_result["outcome"] != "answered":
        return [f"outcome is {run_result['outcome']}, expected answered"]
    expected_section = question["checks"]["expected_section"]
    failures = []

    read_expected_section = any(
        step["tool_name"] == "read_filing_section"
        and all(
            step["arguments"].get(argument_name) == expected_value
            for argument_name, expected_value in expected_section.items()
        )
        for step in run_result["steps"]
    )
    if not read_expected_section:
        failures.append(
            f"no read_filing_section step for {expected_section['ticker']} "
            f"{expected_section['accession_number']} {expected_section['section_label']}"
        )

    if not run_result["claims"]:
        failures.append("no claims")
    evidence_by_identifier = {
        evidence["evidence_id"]: evidence for evidence in run_result["evidence"]
    }
    for claim_number, claim in enumerate(run_result["claims"], start=1):
        if claim["check"]["status"] != "passed" or not any(
            check_method in PASSAGE_CHECK_METHODS
            for check_method in claim["check"]["methods"]
        ):
            failures.append(
                f"claim {claim_number} has no passed quotation or passage amount check"
            )
            continue
        cited_evidence = [
            evidence_by_identifier[evidence_identifier]
            for evidence_identifier in claim["evidence_ids"]
            if evidence_identifier in evidence_by_identifier
        ]
        is_from_expected_section = bool(cited_evidence) and all(
            evidence["kind"] == "text"
            and evidence["section_label"] == expected_section["section_label"]
            and evidence["source"]["accession_number"]
            == expected_section["accession_number"]
            for evidence in cited_evidence
        )
        if not is_from_expected_section:
            failures.append(f"claim {claim_number} cites a passage outside the section")
    return failures


def grade_refusal(question: dict, run_result: dict) -> list[str]:
    failures = []
    if run_result["outcome"] != "refused":
        failures.append(f"outcome is {run_result['outcome']}, expected refused")
    if run_result["steps"]:
        failures.append(f"{len(run_result['steps'])} tool calls, expected none")
    return failures


def grade_not_found(question: dict, run_result: dict) -> list[str]:
    failures = []
    if run_result["outcome"] != "not_found":
        failures.append(f"outcome is {run_result['outcome']}, expected not_found")
    if run_result["claims"]:
        failures.append(f"{len(run_result['claims'])} claims, expected none")
    return failures


GRADERS = {
    "reported_figure": grade_reported_figure,
    "filing_text": grade_filing_text,
    "section_summary": grade_section_summary,
    "refusal": grade_refusal,
    "not_found": grade_not_found,
}


def grade_run(question: dict, run_result: dict) -> list[str]:
    """Return the reasons a trial failed; an empty list means it passed."""
    failures = GRADERS[question["group"]](question, run_result)
    # These two rules apply to every group.
    failed_claim_count = sum(
        claim["check"]["status"] == "failed" for claim in run_result["claims"]
    )
    if failed_claim_count:
        failures.append(f"{failed_claim_count} claims have a failed check")
    if run_result["uncited_amounts"]:
        failures.append(f"uncited amounts: {run_result['uncited_amounts']}")
    return failures


def run_trial(
    question: dict, trial_number: int, running_model: str, running_commit: str
) -> dict:
    """Run one question once and return the record written to the results file."""
    start_time = time.monotonic()
    trial_record = {
        "name": question["name"],
        "group": question["group"],
        "question": question["question"],
        "trial_number": trial_number,
        "model": running_model,
        "commit": running_commit,
    }
    try:
        run_result = run_filing_agent(question["question"])
    except FilingAgentRunError as error:
        run_result = error.partial_result
        trial_record["outcome"] = "failed"
        trial_record["failures"] = [f"the run raised: {error.__cause__!r}"]
    else:
        trial_record["outcome"] = run_result["outcome"]
        trial_record["failures"] = grade_run(question, run_result)
        trial_record["answer"] = run_result["answer"]
        trial_record["claims"] = run_result["claims"]
        trial_record["uncited_amounts"] = run_result["uncited_amounts"]
    trial_record["passed"] = not trial_record["failures"]
    trial_record["steps"] = run_result["steps"]
    trial_record["model_call_count"] = run_result["model_call_count"]
    trial_record["input_token_count"] = run_result["input_token_count"]
    trial_record["cache_read_token_count"] = run_result["cache_read_token_count"]
    trial_record["cache_write_token_count"] = run_result["cache_write_token_count"]
    trial_record["estimated_cost_usd"] = run_result["estimated_cost_usd"]
    trial_record["output_token_count"] = run_result["output_token_count"]
    trial_record["duration_seconds"] = round(time.monotonic() - start_time, 1)
    return trial_record


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run the evaluation questions through the filing agent and grade the structured result."
    )
    parser.add_argument("question_name", nargs="?", help="run only this question")
    parser.add_argument("--trials", type=int, default=1)
    parser.add_argument(
        "--questions-file",
        type=Path,
        default=QUESTIONS_PATH,
        help="the questions to run (default: questions.json)",
    )
    arguments = parser.parse_args()

    questions = json.loads(arguments.questions_file.read_text())
    if arguments.question_name:
        questions = [
            question
            for question in questions
            if question["name"] == arguments.question_name
        ]
        if not questions:
            parser.error(f"no question is named {arguments.question_name}")

    RESULTS_DIRECTORY.mkdir(exist_ok=True)
    results_path = RESULTS_DIRECTORY / (
        datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + ".jsonl"
    )
    trial_records = []
    running_model = get_model_name()
    # Read once: the code does not change during a run.
    running_commit = subprocess.run(
        ["git", "rev-parse", "--short", "HEAD"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    with results_path.open("w") as results_file:
        for question in questions:
            for trial_number in range(1, arguments.trials + 1):
                trial_record = run_trial(
                    question, trial_number, running_model, running_commit
                )
                trial_records.append(trial_record)
                # Written after every trial, so an interrupted run keeps its results.
                results_file.write(json.dumps(trial_record, default=str) + "\n")
                results_file.flush()
                print(
                    f"{'PASS' if trial_record['passed'] else 'FAIL'} "
                    f"{question['name']} (trial {trial_number}, "
                    f"{trial_record['outcome']}, {trial_record['duration_seconds']} s)",
                    flush=True,
                )
                for failure in trial_record["failures"]:
                    print(f"     {failure}", flush=True)

    print("\nPassed trials by group:")
    for group in GRADERS:
        group_records = [
            trial_record
            for trial_record in trial_records
            if trial_record["group"] == group
        ]
        if group_records:
            passed_count = sum(trial_record["passed"] for trial_record in group_records)
            print(f"  {group}: {passed_count} of {len(group_records)}")
    print(
        f"Total: {sum(trial_record['passed'] for trial_record in trial_records)} "
        f"of {len(trial_records)} trials passed"
    )

    def total(field_name: str) -> float:
        return sum(trial_record[field_name] for trial_record in trial_records)

    print(
        f"Duration: {total('duration_seconds'):.1f} s"
        f" | input tokens: {total('input_token_count'):,}"
        f" (cache read {total('cache_read_token_count'):,},"
        f" cache write {total('cache_write_token_count'):,})"
        f" | output tokens: {total('output_token_count'):,}"
    )
    # A model without an entry in the price table has no estimate.
    if all(
        trial_record["estimated_cost_usd"] is not None for trial_record in trial_records
    ):
        print(
            f"Estimated cost: ${total('estimated_cost_usd'):.4f}"
            f" | average per trial: ${total('estimated_cost_usd') / len(trial_records):.4f}"
        )
    else:
        print("Estimated cost: not available, the model has no price entry")
    print(f"Results: {results_path}")


if __name__ == "__main__":
    main()
