"""Score a filing's paragraphs against a query by meaning, using embeddings.

An embedding model turns a piece of text into a list of numbers, so that texts
with a similar meaning get similar numbers even when they share no words. The
model runs on this machine; no text is sent to an outside service.

This module only turns texts into vectors and scores. Finding the filing and
reading its paragraphs is done by the caller, tools.search_filing_passages.
"""

from pathlib import Path

import numpy
from fastembed import TextEmbedding

# A small English model: 384 numbers per text, at most 512 tokens of input.
EMBEDDING_MODEL_NAME = "BAAI/bge-small-en-v1.5"

embedding_model = TextEmbedding(model_name=EMBEDDING_MODEL_NAME)

# Vectors are also saved as files, one per filing, so a later run of the program
# reads them instead of computing them again. The folder is backend/
# embedding_vectors/<model name>/, so vectors of another model never mix in.
# The files are computed results, not source: the folder is in .gitignore.
VECTOR_DIRECTORY = (
    Path(__file__).resolve().parents[3]
    / "embedding_vectors"
    / EMBEDDING_MODEL_NAME.replace("/", "--")
)

# Vectors already computed or read from a file, kept while the program runs.
# The key is a filing's accession number; the value is the vectors of that
# filing's paragraphs, one row per paragraph.
paragraph_vectors_by_accession_number: dict[str, numpy.ndarray] = {}


def embed_paragraphs(
    accession_number: str, paragraph_texts: list[str]
) -> numpy.ndarray:
    """Return the vectors of one filing's paragraphs, one row per paragraph.

    Row 0 is the vector of paragraph_texts[0]. The vectors are computed once
    per filing, about two minutes, and reused from memory or from a file.
    """
    paragraph_vectors = paragraph_vectors_by_accession_number.get(accession_number)
    vector_path = VECTOR_DIRECTORY / f"{accession_number}.npy"
    if paragraph_vectors is None and vector_path.exists():
        paragraph_vectors = numpy.load(vector_path)
    # Vectors with another number of rows belong to an older set of paragraphs;
    # ignore them and compute again.
    if paragraph_vectors is None or len(paragraph_vectors) != len(paragraph_texts):
        # passage_embed yields one vector per paragraph, in the same order.
        paragraph_vector_list = list(embedding_model.passage_embed(paragraph_texts))
        # One row per paragraph, 384 columns.
        paragraph_vectors = numpy.array(paragraph_vector_list)
        VECTOR_DIRECTORY.mkdir(parents=True, exist_ok=True)
        numpy.save(vector_path, paragraph_vectors)
    # Keep the result, so the next call for this filing returns at once.
    paragraph_vectors_by_accession_number[accession_number] = paragraph_vectors
    return paragraph_vectors


def score_paragraphs_by_embedding(
    accession_number: str, paragraph_texts: list[str], query: str
) -> numpy.ndarray:
    """Return one similarity score per paragraph, in the order of paragraph_texts."""
    paragraph_vectors = embed_paragraphs(accession_number, paragraph_texts)
    # query_embed yields one vector per text; take the only one.
    query_vector = next(iter(embedding_model.query_embed(query)))
    # The model's vectors have length 1, so the dot product of two vectors is
    # their cosine similarity.
    return paragraph_vectors @ query_vector
