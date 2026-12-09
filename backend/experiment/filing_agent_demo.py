import sys

from app.agents.filing_agent.runner import FilingAgentRunError, run_filing_agent


def print_run_statistics(result: dict) -> None:
    print("model_call_count:", result["model_call_count"])
    print("input_token_count:", result["input_token_count"])
    print("output_token_count:", result["output_token_count"])
    print("steps:")
    # enumerate numbers the steps from 1; the number is not stored in the step itself.
    for step_number, step in enumerate(result["steps"], start=1):
        print(
            f"{step_number}. {step['tool_name']} {step['arguments']} "
            f"{step['duration_seconds']:.2f}s {step['evidence_ids']}"
        )
    print("evidence:")
    for evidence in result["evidence"]:
        # The two kinds keep their content in different places.
        if evidence["kind"] == "reported_numeric":
            record = evidence["record"]
            summary = f"{record['concept']} {record['value']} {record['end_date']}"
        else:
            # A passage can be long; the first 80 characters are enough to recognize it.
            summary = (
                f"paragraph {evidence['paragraph_number']}: {evidence['text'][:80]}"
            )
        print(
            f"{evidence['evidence_id']} step {evidence['tool_step_number']} "
            f"{evidence['kind']} {summary}"
        )


def main() -> None:
    if len(sys.argv) < 2:
        print('Usage: python -m experiment.filing_agent_demo "your question"')
        return

    question = sys.argv[1]
    try:
        result = run_filing_agent(question)
    except FilingAgentRunError as error:
        # Show what the run finished before it failed, then let the error through.
        print("The run failed. Finished before the failure:")
        print_run_statistics(error.partial_result)
        raise
    print(result["answer"])
    print("outcome:", result["outcome"])
    print("limit_reached:", result["limit_reached"])
    print("claims:")
    for claim in result["claims"]:
        check = claim["check"]
        print(f"- {check['status']} {check['methods']} {claim['evidence_ids']}")
        print(f"  {claim['text']}")
        for failure in check["failures"]:
            print(f"  failure: {failure}")
    print("uncited_amounts:", result["uncited_amounts"])
    print("claim_check_statistics:", result["claim_check_statistics"])
    print_run_statistics(result)


if __name__ == "__main__":
    main()
