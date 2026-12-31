"""Search a filing's text by combining the keyword and the embedding search.

Each search ranks the paragraphs its own way: the keyword search by shared
words, the embedding search by meaning. Reciprocal rank fusion merges the two
rankings by position only, so the two kinds of score never have to be compared.

Measured with evaluation/filing_agent/measure_retrieval.py and not used by the
agent: on the retrieval set it scored below the embedding search alone.
"""

from app.agents.filing_agent.tools import MAXIMUM_PASSAGES, search_filing_passages

# How many paragraphs each search contributes. More than the five returned, so
# a paragraph both searches place just below their first five can still win.
CANDIDATE_COUNT = 20

# The usual constant of reciprocal rank fusion. It keeps the scores of
# neighbouring ranks close, so being found by both searches counts for more
# than the exact rank in one of them.
RANK_CONSTANT = 60


def fuse_rankings(rankings: list[list[int]]) -> list[int]:
    """Merge rankings of paragraph numbers with reciprocal rank fusion.

    A paragraph at rank r of one ranking (the best is rank 1) gets
    1 / (RANK_CONSTANT + r) from it; its scores from all rankings are added.
    Returns every paragraph number, highest total first. Equal totals are
    ordered by paragraph number, so the result is the same on every run.
    """
    fused_scores: dict[int, float] = {}
    for ranking in rankings:
        for rank, paragraph_number in enumerate(ranking, start=1):
            fused_scores[paragraph_number] = fused_scores.get(
                paragraph_number, 0
            ) + 1 / (RANK_CONSTANT + rank)
    return sorted(
        fused_scores,
        key=lambda paragraph_number: (
            -fused_scores[paragraph_number],
            paragraph_number,
        ),
    )


def rank_paragraphs_by_hybrid(
    ticker: str, accession_number: str, query: str
) -> list[int]:
    """Return up to five paragraph numbers, fused from both searches, best first."""
    rankings = []
    for search_method in ("keyword", "embedding"):
        search_result = search_filing_passages(
            ticker, accession_number, query, search_method, CANDIDATE_COUNT
        )
        rankings.append(
            [passage["paragraph_number"] for passage in search_result["passages"]]
        )
    return fuse_rankings(rankings)[:MAXIMUM_PASSAGES]
