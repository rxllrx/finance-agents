"""Grade whether saved section summaries cover their reference key points, with a model.

From backend/:
    .venv/bin/python evaluation/filing_agent/grade_summary_coverage.py evaluation/filing_agent/results/20261208T185022Z.jsonl
    .venv/bin/python evaluation/filing_agent/grade_summary_coverage.py RESULTS_FILE [RESULTS_FILE ...] --output evaluation/filing_agent/reviews/NAME.json

This is a separate step after run_evaluation.py: it reads saved result files, does
not run the agent again and never changes a trial's automatic pass or fail.
Every key point of every section_summary run is one real model call, so it costs money.
What is sent to the model: the verdict rules, the key point and the claim texts.
"""

import argparse
import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from app.agents.filing_agent.model import get_model, get_model_name, invoke_model

EVALUATION_DIRECTORY = Path(__file__).resolve().parent
QUESTIONS_PATH = EVALUATION_DIRECTORY / "questions.json"
# The human review whose rules the grader follows, so both judge by the same text.
HUMAN_REVIEW_PATH = EVALUATION_DIRECTORY / "reviews" / "section_summary_20261205.json"
VERDICTS = ("covered", "partly_covered", "not_covered")
# The coverage_passed rule of the human review: three of the five key points.
MINIMUM_COVERED_KEY_POINTS = 3

SYSTEM_PROMPT_TEMPLATE = """You grade whether a summary of an SEC filing section covers one reference key point.

The summary is given as a numbered list of claims. Judge only from the claim texts; do not use your own knowledge of the company.

Give exactly one verdict:
- covered: {covered}
- partly_covered: {partly_covered}
- not_covered: {not_covered}

List the numbers of the claims your verdict relies on, the most relevant first. For not_covered the list is empty."""


class KeyPointVerdict(BaseModel):
    """The shape the model must answer in."""

    # The reason comes first, so the model writes it before it picks a verdict.
    reason: str = Field(
        description="One sentence: what the claims state or leave out of the key point."
    )
    verdict: Literal["covered", "partly_covered", "not_covered"]
    claim_numbers: list[int]


def grade_key_point(
    grading_model, system_prompt: str, claims: list[dict], key_point: str
) -> dict:
    """Ask the model for the verdict on one key point against the claims of one run."""
    numbered_claims = "\n".join(
        f"{claim_number}. {claim['text']}"
        for claim_number, claim in enumerate(claims, start=1)
    )
    # The claims come before the key point: the five calls of one run then start
    # with the same text, which prompt caching can reuse.
    messages = [
        ("system", system_prompt),
        ("user", f"Claims:\n{numbered_claims}\n\nKey point:\n{key_point}"),
    ]
    key_point_verdict = invoke_model(grading_model, messages)
    return key_point_verdict.model_dump()


def grade_trial(
    grading_model,
    system_prompt: str,
    question: dict,
    trial_record: dict,
    results_path: Path,
) -> dict:
    """Grade the five key points of one saved run and count the verdicts."""
    key_point_records = []
    for key_point_number, key_point in enumerate(
        question["reference_solution"]["key_points"], start=1
    ):
        key_point_verdict = grade_key_point(
            grading_model, system_prompt, trial_record["claims"], key_point
        )
        key_point_records.append(
            {"key_point_number": key_point_number, **key_point_verdict}
        )
        print(
            f"  key point {key_point_number}: {key_point_verdict['verdict']}"
            f" (claims {key_point_verdict['claim_numbers']})",
            flush=True,
        )

    verdict_counts = {
        verdict: sum(
            key_point_record["verdict"] == verdict
            for key_point_record in key_point_records
        )
        for verdict in VERDICTS
    }
    return {
        "name": trial_record["name"],
        "results_file": f"results/{results_path.name}",
        "trial_number": trial_record["trial_number"],
        "key_points": key_point_records,
        "covered_count": verdict_counts["covered"],
        "partly_covered_count": verdict_counts["partly_covered"],
        "not_covered_count": verdict_counts["not_covered"],
        "coverage_passed": verdict_counts["covered"] >= MINIMUM_COVERED_KEY_POINTS,
    }


def print_comparison_with_human_review(
    graded_trials: list[dict], human_review: dict
) -> None:
    """Print the table of human against grader verdicts and every disagreement."""
    human_trials_by_run = {
        (human_trial["name"], human_trial["results_file"]): human_trial
        for human_trial in human_review["trials"]
    }
    # verdict_pair_counts[human verdict][grader verdict] is a number of key points.
    verdict_pair_counts = {
        human_verdict: dict.fromkeys(VERDICTS, 0) for human_verdict in VERDICTS
    }
    disagreements = []
    for graded_trial in graded_trials:
        human_trial = human_trials_by_run[
            (graded_trial["name"], graded_trial["results_file"])
        ]
        for human_key_point, grader_key_point in zip(
            human_trial["key_points"], graded_trial["key_points"]
        ):
            verdict_pair_counts[human_key_point["verdict"]][
                grader_key_point["verdict"]
            ] += 1
            if human_key_point["verdict"] != grader_key_point["verdict"]:
                disagreements.append((graded_trial, human_key_point, grader_key_point))

    print("\nHuman verdict (rows) against grader verdict (columns):")
    print(f"{'':16}" + "".join(f"{verdict:>16}" for verdict in VERDICTS))
    for human_verdict in VERDICTS:
        print(
            f"{human_verdict:16}"
            + "".join(
                f"{verdict_pair_counts[human_verdict][grader_verdict]:>16}"
                for grader_verdict in VERDICTS
            )
        )

    print("\nAgreement by human verdict:")
    for human_verdict in VERDICTS:
        print(
            f"  {human_verdict}: {verdict_pair_counts[human_verdict][human_verdict]}"
            f" of {sum(verdict_pair_counts[human_verdict].values())}"
        )
    key_point_count = sum(
        sum(grader_counts.values()) for grader_counts in verdict_pair_counts.values()
    )
    print(f"  all: {key_point_count - len(disagreements)} of {key_point_count}")

    print(f"\nDisagreements: {len(disagreements)}")
    for graded_trial, human_key_point, grader_key_point in disagreements:
        print(
            f"- {graded_trial['name']} key point {grader_key_point['key_point_number']}:"
            f" human {human_key_point['verdict']}, grader {grader_key_point['verdict']}"
        )
        print(f"    human note: {human_key_point['note']}")
        print(f"    grader reason: {grader_key_point['reason']}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Grade whether saved section summaries cover their reference key points."
    )
    parser.add_argument(
        "results_files", nargs="+", type=Path, help="result files of run_evaluation.py"
    )
    parser.add_argument(
        "--output", type=Path, help="write the verdicts to this review file"
    )
    parser.add_argument(
        "--compare-with-human-review",
        action="store_true",
        help="compare the verdicts with reviews/section_summary_20261205.json",
    )
    arguments = parser.parse_args()

    questions_by_name = {
        question["name"]: question
        for question in json.loads(QUESTIONS_PATH.read_text())
    }
    human_review = json.loads(HUMAN_REVIEW_PATH.read_text())
    rules = human_review["rules"]
    system_prompt = SYSTEM_PROMPT_TEMPLATE.format(**rules)
    # json_schema asks the model service itself to return JSON in the
    # KeyPointVerdict shape; LangChain then turns it into a KeyPointVerdict object.
    grading_model = get_model().with_structured_output(
        KeyPointVerdict, method="json_schema"
    )

    graded_trials = []
    for results_path in arguments.results_files:
        for line in results_path.read_text().splitlines():
            trial_record = json.loads(line)
            if trial_record["group"] != "section_summary":
                continue
            print(
                f"{trial_record['name']} (trial {trial_record['trial_number']},"
                f" {results_path.name})",
                flush=True,
            )
            graded_trial = grade_trial(
                grading_model,
                system_prompt,
                questions_by_name[trial_record["name"]],
                trial_record,
                results_path,
            )
            graded_trials.append(graded_trial)
            print(
                f"  covered {graded_trial['covered_count']} of"
                f" {len(graded_trial['key_points'])}: coverage"
                f" {'passed' if graded_trial['coverage_passed'] else 'failed'}",
                flush=True,
            )

    print(
        f"\nCoverage passed in"
        f" {sum(graded_trial['coverage_passed'] for graded_trial in graded_trials)}"
        f" of {len(graded_trials)} runs"
    )
    if arguments.compare_with_human_review:
        print_comparison_with_human_review(graded_trials, human_review)
    if arguments.output:
        review = {
            "description": "Model coverage review of section_summary runs (#296): whether each reference key point in questions.json is covered by the run's claims.",
            "grader_model": get_model_name(),
            "rules": rules,
            "trials": graded_trials,
        }
        arguments.output.write_text(json.dumps(review, indent=2) + "\n")
        print(f"Review file: {arguments.output}")


if __name__ == "__main__":
    main()
