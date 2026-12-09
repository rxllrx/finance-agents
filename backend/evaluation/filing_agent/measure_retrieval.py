"""Measure recall@5 of a filing text search over the retrieval set.

From backend/:
    .venv/bin/python evaluation/filing_agent/measure_retrieval.py

recall@5 is the share of entries in retrieval_set.json for which at least one
expected paragraph is among the first five paragraphs the search returns.
The script calls no model.
"""

import json
from pathlib import Path

from app.agents.filing_agent.tools import search_filing_text
from app.database import engine

RETRIEVAL_SET_PATH = Path(__file__).resolve().parent / "retrieval_set.json"


def main() -> None:
    # The database engine logs every SQL statement; keep the report readable.
    engine.echo = False

    results = json.loads(RETRIEVAL_SET_PATH.read_text())
    # group -> how many entries were hit and how many there are.
    counts_by_group = {
        "same_words": {"hit": 0, "total": 0},
        "paraphrase": {"hit": 0, "total": 0},
    }
    missed_lines = []

    for result in results:
        returned_paragraphs = []
        search_result = search_filing_text(
            result["ticker"], result["accession_number"], result["query"]
        )

        for passage in search_result["passages"]:
            returned_paragraphs.append(passage["paragraph_number"])

        # A hit: at least one expected paragraph is among the returned ones.
        is_hit = any(
            paragraph_number in result["expected_paragraph_numbers"]
            for paragraph_number in returned_paragraphs
        )
        group_counts = counts_by_group[result["group"]]
        group_counts["total"] += 1
        if is_hit:
            group_counts["hit"] += 1
        else:
            missed_lines.append(
                f"  {result['name']}: expected {result['expected_paragraph_numbers']}, "
                f"returned {returned_paragraphs}"
            )

    print("recall@5")
    total_hit_count = 0
    for group, group_counts in counts_by_group.items():
        print(f"  {group}: {group_counts['hit']}/{group_counts['total']}")
        total_hit_count += group_counts["hit"]
    print(f"  all: {total_hit_count}/{len(results)}")
    print(f"missed: {len(missed_lines)}")
    for missed_line in missed_lines:
        print(missed_line)


if __name__ == "__main__":
    main()
