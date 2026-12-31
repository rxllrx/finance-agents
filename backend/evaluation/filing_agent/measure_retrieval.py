"""Measure recall@5 of a filing text search over the retrieval set.

From backend/:
    .venv/bin/python evaluation/filing_agent/measure_retrieval.py keyword
    .venv/bin/python evaluation/filing_agent/measure_retrieval.py embedding
    .venv/bin/python evaluation/filing_agent/measure_retrieval.py hybrid

keyword is the TF-IDF search and is the default; embedding scores paragraphs
with app/agents/filing_agent/embedding_search.py. Both go through
tools.search_filing_passages, the function behind the agent's
search_filing_text tool, and do not depend on FILING_TEXT_SEARCH_METHOD.
hybrid merges the two rankings, see app/agents/filing_agent/hybrid_search.py.
embedding and hybrid need the vectors of each filing: about two minutes per
filing the first time, read from backend/embedding_vectors/ afterwards.

recall@5 is the share of entries in retrieval_set.json for which at least one
expected paragraph is among the first five paragraphs the search returns.
The script calls no language model; the embedding and hybrid searches run a
local embedding model.
"""

import argparse
import json
from pathlib import Path

from app.agents.filing_agent.hybrid_search import rank_paragraphs_by_hybrid
from app.agents.filing_agent.tools import MAXIMUM_PASSAGES, search_filing_passages
from app.database import engine

RETRIEVAL_SET_PATH = Path(__file__).resolve().parent / "retrieval_set.json"


def search_by_keyword(ticker: str, accession_number: str, query: str) -> list[int]:
    """Return the paragraph numbers the TF-IDF search finds, best match first."""
    search_result = search_filing_passages(
        ticker, accession_number, query, "keyword", MAXIMUM_PASSAGES
    )
    return [passage["paragraph_number"] for passage in search_result["passages"]]


def search_by_embedding(ticker: str, accession_number: str, query: str) -> list[int]:
    """Return the paragraph numbers the embedding search finds, best match first."""
    search_result = search_filing_passages(
        ticker, accession_number, query, "embedding", MAXIMUM_PASSAGES
    )
    return [passage["paragraph_number"] for passage in search_result["passages"]]


# The searches this script can measure, by the name given on the command line.
SEARCH_FUNCTIONS = {
    "keyword": search_by_keyword,
    "embedding": search_by_embedding,
    # Already returns paragraph numbers, so it needs no wrapper.
    "hybrid": rank_paragraphs_by_hybrid,
}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "search_name",
        nargs="?",
        default="keyword",
        choices=sorted(SEARCH_FUNCTIONS),
        help="which search to measure (default: keyword)",
    )
    arguments = parser.parse_args()
    search = SEARCH_FUNCTIONS[arguments.search_name]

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
        returned_paragraphs = search(
            result["ticker"], result["accession_number"], result["query"]
        )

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

    print(f"recall@5 ({arguments.search_name})")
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
